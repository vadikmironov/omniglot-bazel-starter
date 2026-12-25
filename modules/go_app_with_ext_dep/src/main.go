package main

import (
	"bytes"
	"fmt"
	"io"
	"log"
	"log/slog"
	"net/http"
	"os"
	"strings"

	"golang.org/x/net/html"
)

func html_whole_text(r *html.Node) string {
	for r.Type != html.ElementNode {
		switch r.Type {
		case html.DocumentNode:
			r = r.FirstChild
		case html.DoctypeNode:
			r = r.NextSibling
		case html.CommentNode:
			r = r.NextSibling
		}
	}

	var buf bytes.Buffer
	var f func(*html.Node)
	f = func(n *html.Node) {
		if n == nil {
			return
		}
		if n.Type == html.TextNode {
			buf.WriteString(n.Data)
		}
		if n.Type == html.ElementNode {
			f(n.FirstChild)
		}
		if n.NextSibling != nil {
			f(n.NextSibling)
		}
	}

	f(r.FirstChild)

	return buf.String()
}

func main() {
	if err := run(); err != nil {
		slog.Error("Unable to fetch the page", "err", err)
		os.Exit(1)
	}
}

func run() error {
	client := &http.Client{}
	req, err := http.NewRequest("GET", "http://info.cern.ch/", nil)
	if err != nil {
		return fmt.Errorf("creating request: %w", err)
	}

	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("sending request: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("status code: %d", resp.StatusCode)
	}

	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return fmt.Errorf("reading response: %w", err)
	}

	r, err := html.Parse(strings.NewReader(string(body)))
	if err != nil {
		return fmt.Errorf("parsing HTML: %w", err)
	}

	log.Println("\n+++++ HTML content +++++")
	log.Println(html_whole_text(r))
	return nil
}
