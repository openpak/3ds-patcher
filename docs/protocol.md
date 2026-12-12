# Protocol: 3ds-patcher

Fork of Pretendo's nimbus. The Luma patches swap `nintendo.net` / `nintendowifi.net` for
the same-length `openpak.org` in the HTTP, socket (NNCS), account, friends and Miiverse
modules, and the SSL patch disables root-CA verification, so the console reaches OpenPak's
servers for those names.

## Account selection

The **OpenPak** card in the app selects the unofficial friend/account slot (`NASC_ENV_Test`) and installs the bundled OpenPak sysmodule, Miiverse, CA, and plugin files pointing at `account.openpak.org` / `nasc.openpak.org`. Selecting **Nintendo** restores the backed-up originals from `/3ds/openpak/system` and returns to `NASC_ENV_Prod`.
