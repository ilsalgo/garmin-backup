# Garmin Backup

[Italiano](README.md) · **English**

Save all your Garmin Connect activities to your own computer, through a simple interface that opens in your browser. It also collects the summary data in an Excel sheet, one row per activity.

The app runs locally only: your files stay on your computer, or in whichever folder you choose.

> **Disclaimer.** This is an independent project, neither affiliated with nor endorsed by Garmin. Direct downloads use **unofficial** access (the [`garminconnect`](https://github.com/cyberjunky/python-garminconnect) library): it may stop working at any time, and you use it at your own risk. The alternative that needs no login is to [import the official zip](#importing-the-official-zip). "Garmin" and "Garmin Connect" are trademarks of their respective owners.

<img src="docs/backup.png" alt="Backup in progress, with progress bar and activity list" width="700">

*Screenshots taken in demo mode, with fake data.*

## Features

- **Full or incremental backup**: the first run downloads your whole history, later runs only what is new.
- **Three formats**: original FIT (recommended), GPX and TCX.
- **Filters** by date and sport.
- **Imports the official Garmin data export**, with no network or login.
- **Excel sheet** with the summary data, optionally updated after every backup.
- **Pause, stop and resume**: an interrupted backup continues where it left off.
- **Folder picker** to browse your computer, including Google Drive on Chromebooks.
- **Demo mode** with fake data, to try it without an account.

The interface is in Italian. This guide gives the Italian labels with their translation.

## Download the ready-made app (beta)

Get the file for your system from the [Releases](https://github.com/ilsalgo/garmin-backup/releases) page. You do not need Python.

| System | File | First launch |
|---|---|---|
| Windows 10/11 | `…-windows-x64.exe` | "Windows protected your PC" → **More info** → **Run anyway** |
| macOS (Apple silicon) | `…-macos-apple-silicon.zip` | Unzip, try to open it, then **System Settings** → **Privacy & Security** → **Open Anyway** |
| macOS (Intel) | `…-macos-intel.zip` | As above |
| Linux (PC) | `…-linux-x64.tar.gz` | `tar xzf GarminBackup-*.tar.gz && ./GarminBackup` |
| Linux ARM and ARM Chromebooks | `…-linux-arm64.tar.gz` | As above |

The warning appears because the apps do not have a paid digital signature. A small window opens and the app appears in your browser: press **Apri nel browser** (Open in browser) to reopen the page and **Esci** (Quit) to close the app.

This is a beta: the apps are built and tested automatically on each system, but have not been used by hand on Windows or macOS yet.

The first time you create an Excel sheet you need a connection: the app downloads Garmin's FIT component (240 KB) from PyPI, because its license does not allow bundling it.

## Run from source

On Linux, or a Chromebook with Linux enabled, you need Python 3.12 or later with the `venv` module, and a browser. On Debian and Ubuntu:

    sudo apt install git python3 python3-venv

Then:

    git clone https://github.com/ilsalgo/garmin-backup.git
    cd garmin-backup
    ./avvia.sh

On first run the script creates a Python environment in the `.venv` folder and installs the dependencies. It then opens <http://localhost:8765>. To quit, press `Ctrl+C` in the terminal.

| Option | Effect |
|---|---|
| `--demo` | Fake data, no contact with Garmin. Any email and password will do |
| `--port 8766` | Use another port |
| `--no-browser` | Do not open the browser automatically |

To update: `git pull`, then `.venv/bin/pip install -r requirements.txt`.

## Usage

<img src="docs/opzioni.png" alt="Archive folder and backup options" width="700">

### First backup

1. Under **Accedi a Garmin** (Log in to Garmin), enter your email and password. If you use two-step verification, the app asks for the code.
2. Under **Cartella dell'archivio** (Archive folder), press **Sfoglia…** (Browse) and choose where to save.
3. Under **Nuovo backup** (New backup), keep **Solo le attività nuove** (New activities only) and **FIT originale** (Original FIT), then press **Avvia backup** (Start backup).

With many activities the first backup takes a while, because the app waits between downloads: at the cautious speed, 1,000 activities take at least 67 minutes. You can pause or stop it.

| What to download | When to use it |
|---|---|
| Solo le attività nuove (New activities only) | Normal use |
| Ricontrolla tutto (Recheck everything) | To also recover files you deleted or moved |
| Scegli date e sport (Choose dates and sports) | To download only part of your history |

Manually entered activities have no original file: the app saves their data as JSON.

### Importing the official zip

This is the most cautious way to recover a long history.

1. Request the export from Garmin's [data management page](https://www.garmin.com/account/datamanagement/exportdata/). Garmin emails you when it is ready.
2. Download the zip without extracting it.
3. Under **Importa lo zip di Garmin** (Import the Garmin zip), press **Sfoglia…** (Browse), select it and press **Importa** (Import).

The zip is not modified. It also contains data the app does not import, such as sleep and daily heart rate, so keep it.

### Excel sheet

Under **Foglio Excel**, choose a name and location, then press **Crea o aggiorna il file** (Create or update the file). With **Aggiorna da solo** (Update automatically), new activities are added after every backup or import.

- The main columns come first, with Italian headings, followed by the other summary fields under their official FIT names (`session.`, `time_in_zone.`, `ciq.` for Connect IQ apps…).
- It does not contain second-by-second recordings: those stay in the FIT files.
- Activities without a FIT file only get the basic columns.
- New activities are added at the bottom. Your edits and any columns you add are kept.
- Do not rename the `Attività` sheet or the `ID attività` column: the app uses them to recognise the rows.
- Keep charts in another file. If the sheet contains charts or images, the app leaves it untouched so as not to delete them.
- The format is `.xlsx`, which opens in Excel, LibreOffice and Google Sheets.

<img src="docs/excel.png" alt="Excel sheet name, location and automatic update" width="700">

### Google Drive

On Windows and macOS, install **Google Drive for desktop**: its folder appears under **Sfoglia…** (Browse). On a Chromebook:

1. In the **Files** app, right-click **My Drive** or one of its folders.
2. Choose **Share with Linux**.
3. In Garmin Backup, press **Sfoglia…** (Browse), then **Google Drive**.

On Chromebooks the same goes for the Downloads folder and external drives. If you change folder, the next backup copies the files you already have instead of downloading them again; the old ones stay where they are.

<img src="docs/cartelle.png" alt="Dialog for choosing the archive folder" width="700">

## Where your data goes

| What | Where |
|---|---|
| Activities | `~/Garmin Backup/YEAR/2026-12-20_0815_corsa_10.2km.fit` (you can change the folder) |
| Activity list | `indice.csv` in the archive folder |
| App index | `.garmin-backup.db` in the same folder, or `~/.local/share/garmin-backup` if the archive is on Google Drive |
| Settings | `~/.config/garmin-backup/settings.json` |
| Garmin login | `~/.garminconnect/garmin_tokens.json` |

`~` is your home folder: `C:\Users\NAME` on Windows, `/Users/NAME` on macOS.

## Privacy and security

- Your password is sent only to Garmin and is never saved.
- `garmin_tokens.json` gives access to your account: **treat it like a password and do not share it**. To remove the saved login, delete it.
- The app only answers requests from this computer (`127.0.0.1`) and sends no analytics to anyone.
- Activity files and the Excel sheet may contain your starting location, which is often your home, as well as heart rate, weight and age. Check them before sharing.

## Limits towards Garmin

To avoid overloading Garmin's servers, the app:

- waits 4 seconds between downloads (2 at normal speed);
- stops if Garmin answers "too many requests" and does not retry for an hour;
- stops after 5 errors in a row;
- never repeats a rejected login on its own.

This lowers the risk of being blocked, but cannot rule it out.

## Troubleshooting

| Problem | Solution |
|---|---|
| "La porta 8765 è occupata" (port in use) | `./avvia.sh --port 8766` |
| `venv` error on first run | Install `python3-venv`, delete the `.venv` folder and try again |
| Login stops working | Garmin may have changed it: check for a newer version of `garminconnect` and update it in `requirements.txt` |
| Google Drive or Downloads not showing | Chromebook: share the folder with Linux from the Files app. Windows and macOS: install Google Drive for desktop |
| "File Excel non aggiornato: non posso scriverlo" (cannot write the Excel file) | Close the file in Excel and try again |
| The ready-made app does not open | Check `~/.local/share/garmin-backup/errori.log` and open an issue, after removing any personal data |
| "Garmin ha chiesto di rallentare" (Garmin asked to slow down) | Wait for the time shown, without retrying |

## Development

The server uses Python's standard library, the interface is HTML, CSS and JavaScript with no framework, and the index is SQLite.

| File | Purpose |
|---|---|
| `app/server.py` | Local server, settings, login |
| `app/job.py` | Backup from Garmin Connect |
| `app/importer.py` | Zip import |
| `app/archive.py` | File names, saving, index |
| `app/fitdata.py` | FIT file reading |
| `app/excel.py` | Excel sheet |
| `app/browse.py` | Folder picker |
| `app/fitprofile.py` | Garmin's FIT component |
| `app/system.py`, `app/window.py` | System differences, small window of the ready-made apps |
| `app/demo.py` | Fake Garmin for the demo and tests |
| `app/web/` | Interface |

The tests never contact Garmin. After the first run:

    .venv/bin/python -m unittest

The ready-made apps are built with `pacchetto/crea.py`. GitHub Actions builds and tests them on every change, and publishes them when a `v*` tag matching the version in `app/__init__.py` is pushed.

In demo mode, the password `errata` simulates a rejected login, `limite` a temporary block and `mfa` two-step verification (code `123456`).

## License

The code is under the [MIT](LICENSE) license. The Archivo font is under the [SIL Open Font License](app/web/OFL-archivo.txt). Dependencies keep their own licenses, listed in `LICENZE.txt` in the releases; `garmin-fit-sdk` is subject to Garmin's FIT Protocol License Agreement.
