smoke:
    scripts/smoke.sh

e2e *args:
    scripts/e2e.sh {{args}}

load-test *args:
    scripts/load-test.sh {{args}}

checkpoint-e2e *args:
    scripts/checkpoint-e2e.sh {{args}}
