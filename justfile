# Commands of the repository. `just` lists them.

host := "patsvm"

default:
    @just --list

# The checks CI runs, on this machine.
check:
    uv run ruff check
    uv run pytest -q
    uv run checky catalog
    cd dashboard && pnpm lint && pnpm typecheck && pnpm test && pnpm build

# Build the image of the commit that is checked out, for the server (linux/amd64).
build:
    deploy/local-deploy.sh build

# Build the image, copy it to the server over SSH and start it there, with compose.yaml and nginx.conf.
deploy host=host:
    deploy/local-deploy.sh deploy {{host}}

# The checks, then the deploy.
ship host=host: check (deploy host)

# The last log lines of the containers on the server.
logs host=host:
    ssh {{host}} 'cd /opt/checky && sudo docker compose --env-file image.env logs --tail 50'
