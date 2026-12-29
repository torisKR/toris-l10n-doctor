# Contributing

Use a minimal synthetic localization catalog. Do not include unreleased games,
customer text, credentials, or private app resources in issues or tests.

1. Describe the workflow that failed, its expected result, and the exact
   command (redact private paths).
2. Include the smallest reproducible input and expected exit status.
3. Add a test that invokes the real module command when changing its behavior.
   Preserve current valid JSON report and exit contracts unless the change is
   explicitly versioned and documented.
4. Run:

   ```sh
   python -B -m unittest discover -s tests -v
   python -B tests/example_workflow.py
   ```

Changes should not mutate source catalogs, execute catalog contents, fetch
network dependencies, or broaden format support without tests and explicit
limits. Keep unsupported syntax warnings and limitations accurate. Public
changes should pass all four native CI jobs before merging, and independent
review should check the actual app/game developer entrypoint.

Discussion and pull requests are welcome. No external usage or grant-program
qualification is implied solely by publishing this tool.
