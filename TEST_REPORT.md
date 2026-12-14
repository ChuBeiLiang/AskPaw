# AskPaw 0.2 verification

2026-10-22. Windows x64 / Python 3.12.7 / Qt 5.15.2.

17 automated tests: 16 passed; one localhost network integration test skipped
because this sandbox rejects loopback client connections (WinError 10013).

New regression coverage: connected restart discovers models; server-returned
model catalog shapes are supported; a real question leaves the example and
does not include canned answers; oversized old geometry is clamped to monitor
work area; negative monitor coordinates; correct Win64 input structure and
balanced Ctrl+C events. Existing auth, DPAPI, file corruption, SSE failure and
Markdown export tests pass.

The desktop model-discovery and streamed-answer regression uses fake OAuth
and fake SSE transport. It is NOT a live ChatGPT service test.

Offline UI checks: 360x540 and 320x430 layouts, example exit, quoted-text import,
prompt preservation, notes and settings. Screenshots inspected after fixes.
Per-message height calculation was replaced with one scrollable transcript.

Not verified in this host: real OpenAI authorization/plan inference; browser
extension -> localhost -> desktop; actual Ctrl+Alt+Q input capture/global
shortcuts, focus, edge-resize and always-on-top against other applications.

The application keeps authorization/model failures visible and exports
sanitized diagnostics. There is no paid API-key fallback.
