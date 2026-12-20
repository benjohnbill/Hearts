# make case ID=K00 discovers tests/K00/{positive,negative}.py. Both must
# verify their outcome and exit zero. Each gets an empty HEARTS_FIXTURE.
# Use HEARTS_NOW, bind HEARTS_HOST:HEARTS_PORT (port 0) or publish dynamic
# loopback ports in a declared compose/<ID>.yaml. Never log credentials.
# make check inspects working changes; the optional pre-commit checks the index:
#   git -c core.hooksPath=tests/runner commit ...
# On branches other than work/<ID>, supply the owner: ID=K00 git commit ...
# make preflight reports committed HEAD. Optional WEB_HANDOFF and ANDROID_HANDOFF
# name local JSON files outside the checkout. Fetch origin first for ancestry.
# Exit zero covers sources and supplied synthetic reports, not permission to deploy.
override ID := $(value ID)
export ID
export HEARTS_COMPOSE_FLAGS := $(foreach file,compose.yaml $(wildcard compose/*.yaml),-f $(file))

.PHONY: check case preflight
check case:
	@python3 -IB tests/runner/run.py $@
	@if [ "$@" = check ]; then python3 -IB tests/runner/preflight.py --offline; fi

preflight:
	@python3 -IB tests/runner/preflight.py
