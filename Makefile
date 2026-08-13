.PHONY: build test web release clean smoke

export PATH := $(HOME)/.local/go/bin:$(PATH)

build:
	mkdir -p bin
	go build -o bin/infohub-api ./cmd/infohub-api
	go build -o bin/infohub-agent ./cmd/infohub-agent

test:
	go test ./...
	cd web && npm test

web:
	cd web && npm run build

smoke: build web
	./scripts/smoke.sh

release: web
	mkdir -p bin/release
	GOOS=linux GOARCH=amd64 go build -o bin/release/infohub-api-linux-amd64 ./cmd/infohub-api
	GOOS=linux GOARCH=arm64 go build -o bin/release/infohub-api-linux-arm64 ./cmd/infohub-api
	GOOS=linux GOARCH=amd64 go build -o bin/release/infohub-agent-linux-amd64 ./cmd/infohub-agent
	GOOS=linux GOARCH=arm64 go build -o bin/release/infohub-agent-linux-arm64 ./cmd/infohub-agent
	GOOS=windows GOARCH=amd64 go build -o bin/release/infohub-agent-windows-amd64.exe ./cmd/infohub-agent

clean:
	rm -rf bin web/dist data agent-data
