package services

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/rishabh26raj/priceiq/backend-go/clients"
)

func TestCompetitorSearchRetriesAfterEmptyResult(t *testing.T) {
	calls := 0
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		count := 0
		if calls > 1 {
			count = 1
		}
		fmt.Fprintf(w, `{"summary":{"listings":%d}}`, count)
	}))
	defer upstream.Close()
	cache, err := clients.NewCache("")
	if err != nil {
		t.Fatal(err)
	}
	s := Service{Cache: cache, AI: clients.NewAIClient(upstream.URL, "", time.Second)}
	for _, wantHit := range []bool{false, false, true} {
		out, err := s.SearchCompetitors(context.Background(), "store", "milk")
		if err != nil {
			t.Fatal(err)
		}
		if hit := out["cache"].(map[string]any)["hit"]; hit != wantHit {
			t.Fatalf("cache hit = %v, want %v", hit, wantHit)
		}
	}
}
