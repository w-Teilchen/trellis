# trellis: run `just` for the list

default:
    @just --list

# run the tests
test:
    python3 -W error tests/test_trellis.py

# build a bundle and print the prompt, spending nothing
dry:
    bin/trellis run --dry-run
