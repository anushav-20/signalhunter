# Contributing

1. Create a virtual environment and run `pip install -r requirements-dev.txt`.
2. Create a branch from `main`.
3. Make the change and add or update tests.
4. Run `pytest -q`. All tests must pass.
5. Open a pull request. CI must be green.

## Pull request checklist

- [ ] Tests cover the change, including the failure path
- [ ] No secrets or `.env` files committed
- [ ] New configuration is documented in the README and `.env.example`
- [ ] Docs updated if behaviour changed
