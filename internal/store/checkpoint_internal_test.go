package store

import (
	"context"
	"testing"
	"time"
)

func openCheckpointTestStore(t *testing.T) *Store {
	t.Helper()
	mig, err := DefaultMigrationSQL()
	if err != nil {
		t.Fatal(err)
	}
	st, err := Open(t.TempDir(), time.Minute, mig)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.Close() })
	return st
}

func connBusyTimeout(t *testing.T, ctx context.Context, st *Store) int {
	t.Helper()
	conn, err := st.db.Conn(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	var v int
	if err := conn.QueryRowContext(ctx, `PRAGMA busy_timeout`).Scan(&v); err != nil {
		t.Fatal(err)
	}
	return v
}

// The busy_timeout assertion reads the very connection that ran the checkpoint,
// while a reader still pins the WAL (so TRUNCATE is genuinely busy).
func TestCheckpointConnRestoresBusyTimeoutOnSameConn(t *testing.T) {
	ctx := context.Background()
	st := openCheckpointTestStore(t)

	if err := st.EnsureAdminToken("one"); err != nil {
		t.Fatal(err)
	}
	readTx, err := st.db.Begin()
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = readTx.Rollback() }()
	var n int
	if err := readTx.QueryRow(`SELECT COUNT(*) FROM admin_tokens`).Scan(&n); err != nil {
		t.Fatal(err)
	}
	// Write after the reader's snapshot so the WAL cannot be fully checkpointed/truncated.
	if err := st.EnsureAdminToken("two"); err != nil {
		t.Fatal(err)
	}

	conn, err := st.db.Conn(ctx)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()

	start := time.Now()
	if err := checkpointConn(ctx, conn); err != nil {
		t.Fatalf("checkpointConn: %v", err)
	}
	if elapsed := time.Since(start); elapsed > time.Second {
		t.Fatalf("checkpoint blocked on the pinned reader for %v", elapsed)
	}

	// Reader is still pinned here; read the timeout from the checkpoint connection itself.
	var got int
	if err := conn.QueryRowContext(ctx, `PRAGMA busy_timeout`).Scan(&got); err != nil {
		t.Fatal(err)
	}
	if got != sqliteBusyTimeoutMs {
		t.Fatalf("checkpoint connection busy_timeout=%d, want %d", got, sqliteBusyTimeoutMs)
	}
}

// If restoring busy_timeout fails (for any reason), the connection must be
// discarded rather than returned to the pool with busy_timeout=0.
func TestCheckpointDiscardsConnWhenRestoreFails(t *testing.T) {
	ctx := context.Background()
	st := openCheckpointTestStore(t)
	// One pooled connection: if the checkpoint conn were reused, the next
	// borrower would see busy_timeout=0; a discarded conn is replaced by a fresh
	// one that gets the DSN default.
	st.db.SetMaxOpenConns(1)
	st.db.SetMaxIdleConns(1)

	orig := restoreBusyTimeoutSQL
	restoreBusyTimeoutSQL = `THIS IS NOT SQL`
	defer func() { restoreBusyTimeoutSQL = orig }()

	if err := st.checkpointWAL(ctx); err != nil {
		t.Fatalf("checkpointWAL should not fail on restore error: %v", err)
	}
	restoreBusyTimeoutSQL = orig

	if got := connBusyTimeout(t, ctx, st); got != sqliteBusyTimeoutMs {
		t.Fatalf("pool handed out a connection with busy_timeout=%d after failed restore, want %d", got, sqliteBusyTimeoutMs)
	}
}

// A cancelled context must still leave the connection with its default timeout.
func TestCheckpointCancelledStillRestoresTimeout(t *testing.T) {
	st := openCheckpointTestStore(t)
	st.db.SetMaxOpenConns(1)
	st.db.SetMaxIdleConns(1)

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := st.checkpointWAL(ctx); err == nil {
		t.Fatal("expected error from cancelled context")
	}
	if got := connBusyTimeout(t, context.Background(), st); got != sqliteBusyTimeoutMs {
		t.Fatalf("busy_timeout=%d after cancelled checkpoint, want %d", got, sqliteBusyTimeoutMs)
	}
}
