#!/usr/bin/env python3
"""Source-checkout entry point; installed users can run `shamir serve`."""

from shamir.web import app as app
from shamir.web import run

if __name__ == "__main__":
    run()
