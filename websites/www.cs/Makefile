.PHONY: help deploy deploy-games up down live-url url parity test protocol sim-vectors e2e e2e-changed screenshots admin-smoke music-e2e stats-e2e

.DEFAULT_GOAL := help

SSHPASS_FILE ?= $(HOME)/.ssh/.passwd.siue
HOST ?= wgrim@www.cs.siue.edu

# Local docker runs through the repo-root project, which includes this
# site's compose.yaml; these targets touch only this site's services.
COMPOSE ?= docker compose -f ../../compose.yaml
SERVICES := www-cs-php www-cs-nginx
export COMPOSE

##@ Help
help: ## Show this list
	@color=; if [ -t 1 ] && [ -z "$$NO_COLOR" ]; then color=1; fi; \
	awk -v color="$$color" '\
		/^##@ / { n++; head[n] = substr($$0, 5); next } \
		/^[a-z][a-z0-9-]*:.*##/ { \
			i = index($$0, "##"); d = substr($$0, i + 2); sub(/^ +/, "", d); \
			name = substr($$0, 1, index($$0, ":") - 1); \
			m++; sec[m] = n; nm[m] = name; ds[m] = d; \
			if (length(name) > w) w = length(name) } \
		END { for (k = 1; k <= m; k++) { \
			if (sec[k] != last) { last = sec[k]; \
				if (k > 1) print ""; \
				printf(color ? "\033[1m%s\033[0m\n" : "%s\n", head[last]) } \
			printf(color ? "  \033[36m%-" w "s\033[0m  %s\n" : "  %-" w "s  %s\n", nm[k], ds[k]) } }' $(MAKEFILE_LIST)

##@ Site
deploy: ## Upload what changed to www.cs.siue.edu (options: see README)
	@HOST="$(HOST)" SSHPASS_FILE="$(SSHPASS_FILE)" ./deploy.sh

# The games' DreamHost login is a key, never the SIUE password file: the
# target passes no SSHPASS_FILE. GAMES_HOST defaults to the operator's dh
# alias; SSH_KEY to a key file (CI writes it from the 'Dreamhost Deploys'
# Vault item). With neither, ssh uses the agent or the alias's own key.
GAMES_HOST ?= dh
SSH_KEY ?=

deploy-games: ## Upload the games to happystl.com (GAMES_HOST=user@host, SSH_KEY=key file)
	@HOST="$(GAMES_HOST)" SSH_KEY="$(SSH_KEY)" ./games/tools/deploy-games.sh

up: ## Run the site locally in docker
	$(COMPOSE) up -d --build $(SERVICES)
	@$(MAKE) --no-print-directory url

down: ## Stop the local site
	$(COMPOSE) rm --stop --force $(SERVICES)

live-url: ## Print the live site's URL
	@echo "https://www.cs.siue.edu/~wgrim/"

url: ## Print the local docker copy's URL (its port is ephemeral)
	@if port=$$($(COMPOSE) port www-cs-nginx 80 2>/dev/null) && [ -n "$$port" ]; then \
		case $$port in *:*) ;; *) port=127.0.0.1:$$port ;; esac; \
		echo "http://$$port/"; \
	else \
		echo "the local docker copy is not running (make up)" >&2; exit 1; \
	fi

parity: ## Check docker PHP against the server's modules and ini
	./docker/check-parity.sh

##@ Tests
test: ## Run all unit suites (needs make up; see README)
	@for tool in node npm php composer curl; do \
		command -v $$tool >/dev/null || { echo "make test needs $$tool on the PATH (see Prerequisites in the README)" >&2; exit 1; }; \
	done
	cd tests/e2e && npm ci --silent && node_modules/.bin/tsc -p tsconfig.json
	node tests/e2e/select-test.ts
	node tests/e2e/shard-test.ts
	node tests/e2e/select.ts --check
	npm ci --silent && node tools/ts-build.mjs --check
	php tools/site-game-pages.php --check
	php tools/site-versions.php --check
	composer install --quiet --no-interaction
	vendor/bin/phpunit --testsuite site
	vendor/bin/phpunit --testsuite kit
	cd games && npm ci --silent
	for t in games/*/test.sh; do echo "== $$t"; $$t || exit 1; done
	games/units.sh
	$(COMPOSE) exec -T www-cs-php sh -c 'cd /var/www/html && vendor/bin/phpunit --testsuite tankity-docker'
	$(COMPOSE) exec -T www-cs-php sh -c 'cd /var/www/html/games/tankity && php protocol/generate.php --check'
	$(COMPOSE) exec -T www-cs-php sh -c 'cd /var/www/html/games/tankity && php protocol/sim-vectors.php --check'
	@url=$$($(MAKE) --no-print-directory -s url) && \
	if out=$$(curl -sf --max-time 300 "$${url}games/tankity/rooms-web-test.php"); then status=0; else status=$$?; fi; \
	last=$$(printf '%s\n' "$$out" | tail -1); echo "$$last"; \
	if [ $$status -ne 0 ] || [ "$$last" != WEB-OK ]; then printf '%s\n' "$$out" | grep '^FAIL' >&2; echo "rooms-web-test failed (curl $$status)" >&2; exit 1; fi
	@url=$$($(MAKE) --no-print-directory -s url) && tests/tankity-data-deny.sh "$$url"

##@ Tankity fixtures
protocol: ## Rewrite the Tankity room protocol fixtures (needs make up)
	$(COMPOSE) exec -T www-cs-php sh -c 'cd /var/www/html/games/tankity && php protocol/generate.php'

sim-vectors: ## Rewrite the Tankity sim test vectors (needs make up)
	$(COMPOSE) exec -T www-cs-php sh -c 'cd /var/www/html/games/tankity && php protocol/sim-vectors.php'

##@ Browser
e2e: ## Browser suite against the local site (E2E_BASE_URL, E2E_ARGS)
	@url=$${E2E_BASE_URL:-$$($(MAKE) --no-print-directory -s url)} && \
	E2E_BASE_URL=$$url tests/e2e/run.sh $(E2E_ARGS)

screenshots: ## Recapture every game's card still and loop, share image and clip
	@url=$${E2E_BASE_URL:-$$($(MAKE) --no-print-directory -s url)} && \
	cd tests/e2e && npm ci --silent && E2E_BASE_URL=$$url node screenshots.ts $(GAMES) && \
	cd ../.. && php tools/site-game-pages.php

# The specs this branch's changes need (committed, uncommitted and new files
# against origin/main), picked by tests/e2e/select.ts; nothing when none.
e2e-changed: ## Only the browser specs your changes need
	@specs=$$( { git diff --name-only origin/main...HEAD; git diff --name-only HEAD; git ls-files --others --exclude-standard | sed 's|^|websites/www.cs/|'; } | sort -u | node tests/e2e/select.ts ) && \
	echo "e2e: $$specs" && \
	case "$$specs" in NONE) ;; ALL) $(MAKE) --no-print-directory e2e ;; *) $(MAKE) --no-print-directory e2e E2E_ARGS="$$specs" ;; esac

# The admin login end to end in its own docker project (torn down afterwards).
admin-smoke: ## Admin sign-in check in a throwaway docker project
	tests/admin-smoke.sh

# The workroom's and the studio's browser checks against their own docker project, with the
# admin mail capture. Local only.
music-e2e: ## Music workroom and studio browser checks (E2E_ARGS: one spec)
	@python3 music/tools/build-wheel --check >/dev/null || { echo "music-e2e: see music/README.md (the wheel)" >&2; exit 1; }; \
	name=music-e2e-$$$$; files="-f compose.yaml -f compose.admin-local.yaml"; \
	export ADMIN_SMOKE_DIR=/tmp/$$name; \
	trap 'docker compose $$files -p $$name down -v >/dev/null 2>&1' EXIT; \
	docker compose $$files -p $$name up -d --build www-cs-php www-cs-nginx >/dev/null && \
	addr=$$(docker compose $$files -p $$name port www-cs-nginx 80) && port=$${addr##*:} && \
	ready=0; for i in $$(seq 1 60); do if curl -sf -o /dev/null -H 'Host: localhost' "http://127.0.0.1:$$port/admin/login.php"; then ready=1; break; fi; sleep 1; done; \
	test $$ready = 1 || { echo "music-e2e: the stack did not answer" >&2; exit 1; }; \
	docker compose $$files -p $$name exec -T -u apache www-cs-php mkdir -p $$ADMIN_SMOKE_DIR/mail && \
	MUSIC_E2E_COMPOSE="$$files" MUSIC_E2E_PROJECT=$$name MUSIC_E2E_MAIL_DIR=$$ADMIN_SMOKE_DIR/mail \
	MUSIC_PY=$(MUSIC_PY_ABS) \
	E2E_BASE_URL=http://localhost:$$port/ tests/e2e/run.sh -c local.config.ts $(E2E_ARGS) && \
	echo MUSIC-E2E-OK

# The visitor statistics' browser check (tests/e2e/stats.local.ts) on the same throwaway project as music-e2e:
# it needs the admin mail capture to sign in to the dashboard. Local only.
stats-e2e: ## Visitor statistics browser check in a throwaway docker project
	@$(MAKE) --no-print-directory music-e2e E2E_ARGS=stats.local.ts

# Crete's shared Endless bank on happystl.com (https://www.happystl.com/crete-bank/endless-bank.php, every tool's default
# address), worked from this machine or by .github/workflows/crete-verify.yml (every variable is in
# games/crete/README.md, "Making levels for the shared bank"). crete-levels makes new levels with the trusted generator
# (games/crete/tools/generate-bank.ts) and adds them straight to the bank, or with SAVE_ONLY=<dir> saves them there for
# crete-levels-upload (games/crete/tools/upload-bank.ts); served levels are replaced only with ROLLOVER=yes. Each
# crete-levels run appends its numbers as one JSON line to STATS_FILE. crete-bank-status prints how full the bank is
# and crete-verify-levels checks the levels waiting in quarantine (games/crete/tools/verify-bank.ts). crete-bank-backup
# copies every level, read only, into BACKUP_DIR/<UTC time>/ (games/crete/tools/backup-bank.ts) and
# crete-bank-restore puts a backup's served levels the bank no longer holds back (games/crete/tools/restore-bank.ts),
# never retiring one it serves. crete-bank-where shows which folder the bank keeps its levels in and why
# (games/crete/tools/where-bank.ts). The token is
# CRETE_BANK_VERIFIER_TOKEN when it is set (the workflow loads it), otherwise the file CRETE_BANK_TOKEN_FILE (default
# ~/.config/crete/bank-token) when it is readable, otherwise it is read from HashiCorp Vault; it lives in the
# recipe's environment only and is never printed. crete-levels caps the whole run at MEMORY_LIMIT with
# systemd-run --user and sizes its workers by MEMORY_LIMIT; where systemd-run cannot cap it, it refuses to start unless
# ALLOW_UNCAPPED=yes (as on GitHub's runner, a throwaway VM), which runs it uncapped with each worker's heap capped.
.PHONY: crete-levels crete-levels-upload crete-bank-status crete-bank-backup crete-bank-restore crete-bank-where crete-verify-levels
MEMORY_LIMIT ?= 8G
CRETE_VAULT_LOADER = $(abspath ../../.github/scripts/vault_secrets.py)
# The token from CRETE_BANK_TOKEN_FILE when the environment has none and the file is readable, its trailing newlines
# dropped. A file whose mode is not 600 or 400 gets a warning that names the file, never what is in it.
CRETE_TOKEN_FROM_FILE = test -n "$$CRETE_BANK_VERIFIER_TOKEN" || { \
	f="$${CRETE_BANK_TOKEN_FILE:-$$HOME/.config/crete/bank-token}"; \
	if [ -f "$$f" ] && [ -r "$$f" ]; then \
		m=$$(stat -c %a "$$f" 2>/dev/null || stat -f %Lp "$$f" 2>/dev/null); \
		case "$$m" in 600|400) ;; *) echo "$@: warning: $$f has mode $$m, open to more than its owner (chmod 600 it)" >&2;; esac; \
		CRETE_BANK_VERIFIER_TOKEN=$$(cat "$$f"); \
	fi; }; \
	export CRETE_BANK_VERIFIER_TOKEN;
# The token, or a one-line reason and exit 1.
CRETE_TOKEN = $(CRETE_TOKEN_FROM_FILE) test -n "$$CRETE_BANK_VERIFIER_TOKEN" || { \
	command -v python3 >/dev/null || { echo "$@: needs python3 to read the bank's token from HashiCorp Vault" >&2; exit 1; }; \
	CRETE_BANK_VERIFIER_TOKEN=$$(python3 "$(CRETE_VAULT_LOADER)" --title "Crete Config" --field bank-verifier 2>/dev/null) && test -n "$$CRETE_BANK_VERIFIER_TOKEN" || \
		{ echo "$@: could not read the token from HashiCorp Vault (item \"Crete Config\", field bank-verifier); nothing done" >&2; exit 1; }; }; \
	export CRETE_BANK_VERIFIER_TOKEN
# The token when one is to be had, for SAVE_ONLY (which runs without one).
CRETE_TOKEN_IF_ANY = $(CRETE_TOKEN_FROM_FILE) test -n "$$CRETE_BANK_VERIFIER_TOKEN" || ! command -v python3 >/dev/null || \
	CRETE_BANK_VERIFIER_TOKEN=$$(python3 "$(CRETE_VAULT_LOADER)" --title "Crete Config" --field bank-verifier 2>/dev/null) || CRETE_BANK_VERIFIER_TOKEN=; \
	export CRETE_BANK_VERIFIER_TOKEN
CRETE_LEVEL_ARGS = $(if $(DIFFICULTY),--difficulties "$(DIFFICULTY)") $(if $(COUNT_PER_DIFFICULTY),--count "$(COUNT_PER_DIFFICULTY)") \
	$(if $(MINUTES),--minutes "$(MINUTES)",$(if $(COUNT_PER_DIFFICULTY),,--minutes 60)) $(if $(WORKERS),--workers "$(WORKERS)") \
	--rollover "$(or $(ROLLOVER),no)" $(if $(SAVE_ONLY),--save-only "$(SAVE_ONLY)")

##@ Crete shared bank (crete-levels also takes MEMORY_LIMIT=8G WORKERS STATS_FILE ALLOW_UNCAPPED; games/crete/README.md)
crete-levels: ## Make levels (DIFFICULTY COUNT_PER_DIFFICULTY MINUTES ROLLOVER SAVE_ONLY ...)
	@limit=$$(printf '%s' "$(MEMORY_LIMIT)" | tr kmg KMG); \
	case "$$limit" in [0-9]*K|[0-9]*M|[0-9]*G) n=$${limit%?}; case "$$n" in *[!0-9]*) n=;; esac;; *) n=;; esac; \
	test -n "$$n" || { echo "$@: MEMORY_LIMIT must be a size such as 8G, 12g or 12000M" >&2; exit 2; }; \
	case "$$limit" in *K) mb=$$((n / 1024));; *M) mb=$$n;; *G) mb=$$((n * 1024));; esac; \
	node games/crete/tools/generate-bank.ts --plan --memory-mb "$$mb" $(CRETE_LEVEL_ARGS) || exit $$?; \
	cap=; if systemd-run --user --scope -q -p MemoryMax=$$limit -p MemorySwapMax=0 true 2>/dev/null; then \
		cap="systemd-run --user --scope -q -p MemoryMax=$$limit -p MemorySwapMax=0"; \
	elif [ "$(ALLOW_UNCAPPED)" = yes ]; then \
		echo "$@: systemd-run --user cannot cap this run; going on uncapped (ALLOW_UNCAPPED=yes), each worker's heap still capped"; \
	else echo "$@: systemd-run --user cannot cap this run at $$limit here; nothing done (ALLOW_UNCAPPED=yes runs it uncapped)" >&2; exit 1; fi; \
	$(if $(SAVE_ONLY),$(CRETE_TOKEN_IF_ANY),$(CRETE_TOKEN)); \
	stats="$(STATS_FILE)"; test -n "$$stats" || stats="$${XDG_STATE_HOME:-$$HOME/.local/state}/crete/levels-runs.jsonl"; \
	$$cap node games/crete/tools/generate-bank.ts --memory-mb "$$mb" $(CRETE_LEVEL_ARGS) --stats-file "$$stats"

crete-levels-upload: ## Upload levels saved by SAVE_ONLY (FROM=<dir>, DIFFICULTY, ROLLOVER)
	@test -n "$(FROM)" || { echo "usage: make crete-levels-upload FROM=<dir> [DIFFICULTY=easy,medium,hard] [ROLLOVER=yes]" >&2; exit 2; }; \
	$(CRETE_TOKEN); \
	node games/crete/tools/upload-bank.ts --from "$(FROM)" $(if $(DIFFICULTY),--difficulties "$(DIFFICULTY)") --rollover "$(or $(ROLLOVER),no)"

crete-bank-status: ## Show each difficulty's served, waiting, cap and room in the shared bank
	@$(CRETE_TOKEN); \
	node games/crete/tools/generate-bank.ts --status

crete-bank-backup: ## Copy every level of the shared bank here, read only (BACKUP_DIR DIFFICULTY)
	@$(CRETE_TOKEN); \
	into="$(BACKUP_DIR)"; test -n "$$into" || into="$${XDG_DATA_HOME:-$$HOME/.local/share}/crete/bank-backups"; \
	node games/crete/tools/backup-bank.ts --into "$$into" $(if $(DIFFICULTY),--difficulties "$(DIFFICULTY)")

crete-bank-restore: ## Put a backup's levels the bank lost back (FROM=<dir>, DIFFICULTY, DRY_RUN=yes)
	@test -n "$(FROM)" || { echo "usage: make crete-bank-restore FROM=<backup dir> [DIFFICULTY=easy,medium,hard] [DRY_RUN=yes]" >&2; exit 2; }; \
	case "$(or $(DRY_RUN),no)" in yes|no) ;; *) echo "$@: DRY_RUN must be yes or no" >&2; exit 2;; esac; \
	$(CRETE_TOKEN); \
	node games/crete/tools/restore-bank.ts --from "$(FROM)" $(if $(DIFFICULTY),--difficulties "$(DIFFICULTY)") $(if $(filter yes,$(DRY_RUN)),--dry-run)

crete-bank-where: ## Show where the shared bank keeps its levels, read only (JSON=yes)
	@case "$(or $(JSON),no)" in yes|no) ;; *) echo "$@: JSON must be yes or no" >&2; exit 2;; esac; \
	$(CRETE_TOKEN); \
	node games/crete/tools/where-bank.ts $(if $(filter yes,$(JSON)),--json)

crete-verify-levels: ## Check levels waiting in the shared bank (COUNT=25 MINUTES=12)
	@$(CRETE_TOKEN); \
	node games/crete/tools/verify-bank.ts --items "$(or $(COUNT),25)" --minutes "$(or $(MINUTES),12)"

# The music workroom's key and note tool (music/tools/siue-music), run in its own virtualenv.
.PHONY: music-setup music-status music-pickup music-publish music-delete music-rotate music-forget music-mcp music-mcp-setup music-test music-image music-compose-test music-render music-library
MUSIC_PY ?= $(if $(wildcard music/tools/.venv/bin/python),music/tools/.venv/bin/python,python3)
# The tool's interpreter as an absolute path when it is one (the browser check runs it from tests/e2e); a bare python3 stays a command name.
MUSIC_PY_ABS = $(if $(findstring /,$(MUSIC_PY)),$(abspath $(MUSIC_PY)),$(MUSIC_PY))
MUSIC_TOOL = $(MUSIC_PY) music/tools/siue-music

##@ Music workroom
music-setup: ## Guided setup: API keys and notes key (safe to re-run)
	@music/tools/ensure-venv music/tools/.venv music/tools/requirements.txt
	@music/tools/.venv/bin/python music/tools/siue-music setup
music-status: ## Show what is set up and what is missing
	@$(MUSIC_TOOL) keys status || [ $$? -eq 3 ]
music-pickup: ## Download, open and save your waiting notes
	@$(MUSIC_TOOL) pickup
music-publish: ## Upload a draft (PIECE=<id> [VERSION=n])
	@test -n "$(PIECE)" || { echo "usage: make music-publish PIECE=ch1-labyrinth [VERSION=3]" >&2; exit 1; }
	@$(MUSIC_TOOL) publish "$(PIECE)" $(if $(VERSION),--version $(VERSION))
music-delete: ## Delete one published draft (PIECE=<id> VERSION=n)
	@test -n "$(PIECE)" -a -n "$(VERSION)" || { echo "usage: make music-delete PIECE=ch1-labyrinth VERSION=3" >&2; exit 1; }
	@$(MUSIC_TOOL) delete "$(PIECE)" "$(VERSION)"
music-rotate: ## Make a new notes key (earlier notes still open)
	@$(MUSIC_TOOL) keys rotate
music-forget: ## Delete this computer's cached keys
	@$(MUSIC_TOOL) keys forget
music-mcp: ## Run the owner MCP server on stdin and stdout (to test it by hand)
	@$(MUSIC_TOOL) owner-mcp
music-mcp-setup: ## Prepare the owner MCP server and print how to connect your AI
	@music/tools/ensure-venv music/tools/.venv music/tools/requirements-mcp.txt mcp
	@music/tools/.venv/bin/python music/tools/siue-music mcp-setup
music-test: ## Run the key tool's tests
	$(MUSIC_PY) -m unittest discover -s music/tools/tests -t music/tools/tests

##@ Composing (in a container; nothing here talks to the server or 1Password)
MUSIC_IMAGE = siue-music-compose
MUSIC_CACHE ?= $(HOME)/.cache/siue-music
# Capped where systemd is available, so a runaway render cannot take the machine down.
MUSIC_CAP = $(if $(shell command -v systemd-run),systemd-run --user --scope -q -p MemoryMax=4G -p MemorySwapMax=0)
MUSIC_RUN = mkdir -p "$(MUSIC_CACHE)" && $(MUSIC_CAP) podman run --rm --memory=4g --memory-swap=4g -v "$(CURDIR)":/work:z -v "$(MUSIC_CACHE)":/cache:z \
	-e SIUE_MUSIC_CACHE=/cache -w /work/music/compose $(MUSIC_IMAGE)
music-image: ## Build the composing container (sfizz, ffmpeg, Python)
	podman build -t $(MUSIC_IMAGE) -f music/compose/Containerfile music/compose
music-compose-test: ## Run the composing tests in the container
	@$(MUSIC_RUN) python3 -m unittest discover -s tests -t tests
music-render: ## Compose and render a draft (PIECE=<id> VERSION=n [CUT=<name>])
	@test -n "$(PIECE)" -a -n "$(VERSION)" || { echo "usage: make music-render PIECE=crete-title VERSION=1" >&2; exit 1; }
	@$(MUSIC_RUN) python3 -m siue_compose.cli render "$(PIECE)" "$(VERSION)" $(if $(CUT),--cut "$(CUT)")
music-library: ## Rebuild the shared FLAC sample library (music/library/)
	@$(MUSIC_RUN) python3 -m siue_compose.library
