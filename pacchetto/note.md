**Prima versione beta.** I programmi vengono creati e provati in automatico da GitHub su ciascun sistema, ma non ancora usati a mano su Windows e macOS. Se qualcosa non va, apri una segnalazione in *Issues*, senza allegare file di accesso o attività.

| Sistema | File |
|---|---|
| Windows 10/11 (64 bit) | `…-windows-x64.exe` |
| macOS, Mac con chip Apple (M1 e successivi) | `…-macos-apple-silicon.zip` |
| macOS, Mac Intel | `…-macos-intel.zip` |
| Linux, PC | `…-linux-x64.tar.gz` |
| Linux ARM, compresi i Chromebook ARM | `…-linux-arm64.tar.gz` |

**Primo avvio.** I programmi non hanno firma digitale, quindi il sistema mostra un avviso.
- **Windows:** "PC protetto da Windows" → *Ulteriori informazioni* → *Esegui comunque*.
- **macOS:** estrai lo zip, prova ad aprire l'app, poi *Impostazioni di Sistema* → *Privacy e sicurezza* → *Apri comunque*.
- **Linux:** `tar xzf GarminBackup-*.tar.gz && ./GarminBackup`

Si apre una finestrella e l'app compare nel browser. Per chiudere premi **Esci**.

Il primo foglio Excel richiede la connessione: l'app scarica il componente FIT di Garmin, che per licenza non può essere incluso. Progetto indipendente, non affiliato a Garmin.

---

**First beta.** Builds are created and tested automatically on each system, but have not been used by hand on Windows or macOS yet. They are unsigned, so your system shows a warning on first launch:
- **Windows:** *More info* → *Run anyway*.
- **macOS:** unzip, try to open the app, then *System Settings* → *Privacy & Security* → *Open Anyway*.
- **Linux:** `tar xzf GarminBackup-*.tar.gz && ./GarminBackup`

The interface is in Italian; see the [English guide](https://github.com/ilsalgo/garmin-backup/blob/main/README.en.md). Creating the first Excel sheet needs a connection, to download Garmin's FIT component, which cannot be bundled under its license. Independent project, not affiliated with Garmin.

`SHA256SUMS.txt`: impronte dei file / checksums. `LICENZE.txt`: licenze dei componenti / third-party licenses.
