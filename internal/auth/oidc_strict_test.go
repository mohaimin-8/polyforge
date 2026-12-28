package auth_test

import (
	"encoding/json"
	"errors"
	"maps"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"polyforge/internal/auth"
)

// OpenID Connect Core 1.0, sections 2 and 3.1.3.7: sub, exp and iat are required, and a token whose authorized party
// is another client is not ours.
func TestVerifyIDTokenDemandsTheRequiredClaims(t *testing.T) {
	idp := newFakeIdP(t)
	provider := auth.NewOIDCProvider(idp.server.URL, idp.clientID)
	valid := map[string]any{
		"iss": idp.server.URL, "sub": "u", "aud": idp.clientID, "azp": idp.clientID,
		"exp": time.Now().Add(time.Hour).Unix(), "iat": time.Now().Unix(),
	}
	if _, err := provider.VerifyIDToken(t.Context(), idp.signToken(t, valid)); err != nil {
		t.Fatalf("a complete token was rejected: %v", err)
	}
	for _, name := range []string{"sub", "exp", "iat"} {
		t.Run("without "+name, func(t *testing.T) {
			claims := maps.Clone(valid)
			delete(claims, name)
			if _, err := provider.VerifyIDToken(t.Context(), idp.signToken(t, claims)); !errors.Is(err, auth.ErrOIDCTokenInvalid) {
				t.Fatalf("err = %v, want ErrOIDCTokenInvalid", err)
			}
		})
	}
	t.Run("another authorized party", func(t *testing.T) {
		claims := maps.Clone(valid)
		claims["azp"] = "other-client"
		if _, err := provider.VerifyIDToken(t.Context(), idp.signToken(t, claims)); !errors.Is(err, auth.ErrOIDCTokenInvalid) {
			t.Fatalf("err = %v, want ErrOIDCTokenInvalid", err)
		}
	})
}

// discoveryOf serves one body as the discovery document of an IdP.
func discoveryOf(t *testing.T, body func(self string) string) *auth.OIDCProvider {
	t.Helper()
	var server *httptest.Server
	server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(body(server.URL)))
	}))
	t.Cleanup(server.Close)
	return auth.NewOIDCProvider(server.URL, "polyforge-web")
}

func discoveryJSON(issuer, endpoint string) string {
	out, _ := json.Marshal(map[string]string{"issuer": issuer, "authorization_endpoint": endpoint})
	return string(out)
}

// OpenID Connect Discovery 1.0, section 4.3: the document's issuer must be the one it was asked of.
func TestDiscoveryOfAnotherIssuerIsRefused(t *testing.T) {
	pkce, err := auth.NewPKCE()
	if err != nil {
		t.Fatal(err)
	}
	evil := discoveryOf(t, func(string) string { return discoveryJSON("https://evil.example", "https://evil.example/a") })
	if _, err := evil.AuthCodeURL(t.Context(), "https://app/cb", "s", "n", pkce); err == nil || !strings.Contains(err.Error(), "issuer") {
		t.Fatalf("err = %v, want one about the issuer", err)
	}
	honest := discoveryOf(t, func(self string) string { return discoveryJSON(self+"/", self+"/authorize") })
	if _, err := honest.AuthCodeURL(t.Context(), "https://app/cb", "s", "n", pkce); err != nil {
		t.Fatalf("a slash at the end is no other issuer: %v", err)
	}
}

func TestAnAnswerWithoutEndIsRefused(t *testing.T) {
	pkce, err := auth.NewPKCE()
	if err != nil {
		t.Fatal(err)
	}
	long := discoveryOf(t, func(self string) string {
		return strings.Repeat(" ", 2<<20) + discoveryJSON(self, self+"/authorize")
	})
	if _, err := long.AuthCodeURL(t.Context(), "https://app/cb", "s", "n", pkce); err == nil || !strings.Contains(err.Error(), "longer than") {
		t.Fatalf("err = %v, want one about the length", err)
	}
}
