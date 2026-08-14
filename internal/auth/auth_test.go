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

func TestPairingCode(t *testing.T) {
	code, err := auth.NewPairingCode()
	if err != nil {
		t.Fatal(err)
	}
	if len(code) != 6 {
		t.Fatalf("expected 6 digits, got %q", code)
	}
	norm, err := auth.NormalizePairingCode(code[:3] + " " + code[3:])
	if err != nil {
		t.Fatal(err)
	}
	if norm != code {
		t.Fatalf("normalize: got %q want %q", norm, code)
	}
	if _, err := auth.NormalizePairingCode("12"); err == nil {
		t.Fatal("expected invalid code")
	}
}
