package auth_test

import (
	"testing"

	"github.com/SypherXN/InfoHub/internal/auth"
)

func TestHashAndEqual(t *testing.T) {
	tok, err := auth.NewToken("agent")
	if err != nil {
		t.Fatal(err)
	}
	hash := auth.HashToken(tok)
	if !auth.EqualHash(hash, tok) {
		t.Fatal("expected equal")
	}
	if auth.EqualHash(hash, tok+"x") {
		t.Fatal("expected mismatch")
	}
}
