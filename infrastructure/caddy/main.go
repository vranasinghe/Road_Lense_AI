// The unchanged Caddy web server, built here because its own release uses older libraries with known
// flaws. Its version and theirs are in go.mod, their checksums in go.sum.
package main

import (
	caddycmd "github.com/caddyserver/caddy/v2/cmd"
	_ "github.com/caddyserver/caddy/v2/modules/standard"
)

func main() {
	caddycmd.Main()
}
