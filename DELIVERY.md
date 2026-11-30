# Delivery

| File | Supports |
|---|---|
| FAG.exe | Windows 10 and 11, x64 |
| FAG_Legacy.exe | Windows 7 SP1, 8 and 8.1, x64 (built and tested under Wine only, not on real Windows 7) |
| FimfictionArchive_Source.zip | Full source, tests, mock server, build specs, docs |

Windows XP is not supported. See README §10 for why.
Tests were run under Linux/Xvfb (pytest) and under Wine (packaged exes) against a local Fimfiction mock. Live fimfiction.net was blocked by Cloudflare from the build machine.
