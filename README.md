# Garmin Backup

**Italiano** · [English](README.en.md)

Salva sul tuo computer tutte le attività di Garmin Connect, con un'interfaccia semplice che si apre nel browser. Raccoglie anche i dati riassuntivi in un foglio Excel, una riga per attività.

L'app gira solo in locale: i file restano sul tuo computer, o nella cartella che scegli tu.

> **Avvertenza.** Progetto indipendente, non affiliato a Garmin né approvato da Garmin. Il download diretto usa un accesso **non ufficiale** (la libreria [`garminconnect`](https://github.com/cyberjunky/python-garminconnect)): può smettere di funzionare in qualsiasi momento e lo usi a tuo rischio. L'alternativa senza accesso è [importare lo zip ufficiale](#importare-lo-zip-ufficiale). "Garmin" e "Garmin Connect" sono marchi dei rispettivi proprietari.

<img src="docs/backup.png" alt="Backup in corso, con avanzamento ed elenco delle attività" width="700">

*Immagini in modalità demo, con dati finti.*

## Cosa fa

- **Backup completo o incrementale**: la prima volta scarica tutto lo storico, poi solo le attività nuove.
- **Tre formati**: FIT originale (consigliato), GPX e TCX.
- **Filtri** per date e sport.
- **Importa lo zip ufficiale** dei dati Garmin, senza rete e senza accesso.
- **Foglio Excel** con i dati riassuntivi, aggiornabile da solo dopo ogni backup.
- **Pausa, arresto e ripresa**: un backup interrotto riparte da dove era arrivato.
- **Scelta delle cartelle** navigando nel computer, compreso Google Drive sui Chromebook.
- **Modalità demo** con dati finti, per provarla senza un account.

L'interfaccia è in italiano.

## Scaricare il programma pronto (beta)

Dalla pagina [Releases](https://github.com/ilsalgo/garmin-backup/releases) scarica il file per il tuo sistema. Non serve installare Python.

| Sistema | File | Primo avvio |
|---|---|---|
| Windows 10/11 | `…-windows-x64.exe` | "PC protetto da Windows" → **Ulteriori informazioni** → **Esegui comunque** |
| macOS (chip Apple) | `…-macos-apple-silicon.zip` | Estrai, prova ad aprirla, poi **Impostazioni di Sistema** → **Privacy e sicurezza** → **Apri comunque** |
| macOS (Intel) | `…-macos-intel.zip` | Come sopra |
| Linux (PC) | `…-linux-x64.tar.gz` | `tar xzf GarminBackup-*.tar.gz && ./GarminBackup` |
| Linux ARM e Chromebook ARM | `…-linux-arm64.tar.gz` | Come sopra |

L'avviso compare perché i programmi non hanno una firma digitale a pagamento. Si apre una finestrella e l'app compare nel browser: per riaprire la pagina premi **Apri nel browser**, per chiudere **Esci**.

È una beta: i programmi vengono creati e provati in automatico su ciascun sistema, ma su Windows e macOS non sono ancora stati usati a mano.

La prima volta che crei un foglio Excel serve la connessione: l'app scarica da PyPI il componente FIT di Garmin (240 KB), che per licenza non può essere incluso.

## Usare il codice sorgente

Su Linux o su un Chromebook con Linux attivato servono Python 3.12 o successivo, con il modulo `venv`, e un browser. Su Debian e Ubuntu:

    sudo apt install git python3 python3-venv

Poi:

    git clone https://github.com/ilsalgo/garmin-backup.git
    cd garmin-backup
    ./avvia.sh

Al primo avvio lo script crea un ambiente Python nella cartella `.venv` e installa le dipendenze. Poi apre <http://localhost:8765>. Per chiudere l'app premi `Ctrl+C` nel terminale.

| Opzione | Effetto |
|---|---|
| `--demo` | Dati finti, nessun contatto con Garmin. Va bene qualsiasi email e password |
| `--port 8766` | Usa un'altra porta |
| `--no-browser` | Non apre il browser da solo |

Per aggiornarla: `git pull`, poi `.venv/bin/pip install -r requirements.txt`.

## Come si usa

<img src="docs/opzioni.png" alt="Scelta della cartella e opzioni del backup" width="700">

### Primo backup

1. In **Accedi a Garmin** inserisci email e password. Se hai la verifica in due passaggi, l'app chiede il codice.
2. In **Cartella dell'archivio** premi **Sfoglia…** e scegli dove salvare.
3. In **Nuovo backup** lascia **Solo le attività nuove** e **FIT originale**, poi premi **Avvia backup**.

Con molte attività il primo backup richiede tempo, perché l'app aspetta tra un download e l'altro: a velocità prudente, 1.000 attività richiedono almeno 67 minuti. Puoi metterlo in pausa o fermarlo.

| Cosa scaricare | Quando usarlo |
|---|---|
| Solo le attività nuove | Uso normale |
| Ricontrolla tutto | Per recuperare anche file cancellati o spostati |
| Scegli date e sport | Per scaricare solo una parte |

Le attività inserite a mano non hanno un file originale: l'app ne salva i dati in JSON.

### Importare lo zip ufficiale

È il modo più prudente per recuperare un lungo storico.

1. Richiedi l'esportazione dalla pagina di [gestione dei dati Garmin](https://www.garmin.com/account/datamanagement/exportdata/). Garmin invia un'email quando è pronta.
2. Scarica lo zip senza estrarlo.
3. In **Importa lo zip di Garmin** premi **Sfoglia…**, sceglilo e premi **Importa**.

Lo zip non viene modificato. Contiene anche dati che l'app non importa, come sonno e battito giornaliero: conservalo.

### Foglio Excel

Scegli nome e posizione, poi premi **Crea o aggiorna il file**. Con **Aggiorna da solo** le nuove attività si aggiungono dopo ogni backup o importazione.

- Prima ci sono le colonne principali in italiano, poi gli altri campi riassuntivi con il nome ufficiale FIT (`session.`, `time_in_zone.`, `ciq.` per le app Connect IQ…).
- Non contiene le registrazioni secondo per secondo: quelle restano nei file FIT.
- Le attività senza file FIT hanno solo le colonne di base.
- Le attività nuove si aggiungono in fondo. Le tue modifiche e le colonne che aggiungi restano.
- Non rinominare il foglio `Attività` né la colonna `ID attività`: servono all'app per riconoscere le righe.
- Tieni i grafici in un altro file. Se il foglio contiene grafici o immagini, l'app non lo modifica, per non cancellarli.
- Il formato è `.xlsx`, leggibile da Excel, LibreOffice e Fogli Google.

<img src="docs/excel.png" alt="Nome, posizione e aggiornamento del foglio Excel" width="700">

### Google Drive

Su Windows e macOS installa **Google Drive per computer**: la sua cartella compare in **Sfoglia…**. Su un Chromebook:

1. Nell'app **File**, fai clic destro su **Il mio Drive** o su una sua cartella.
2. Scegli **Condividi con Linux**.
3. In Garmin Backup premi **Sfoglia…**, poi **Google Drive**.

Sui Chromebook lo stesso vale per la cartella Download e i dischi esterni. Se cambi cartella, al backup successivo i file già salvati vengono copiati invece di essere riscaricati; quelli vecchi restano dove sono.

<img src="docs/cartelle.png" alt="Finestra per scegliere la cartella dell'archivio" width="700">

## Dove finiscono i dati

| Cosa | Dove |
|---|---|
| Attività | `~/Garmin Backup/ANNO/2026-12-20_0815_corsa_10.2km.fit` (cartella modificabile) |
| Elenco delle attività | `indice.csv` nella cartella dell'archivio |
| Indice dell'app | `.garmin-backup.db` nella stessa cartella, oppure `~/.local/share/garmin-backup` se l'archivio è su Google Drive |
| Impostazioni | `~/.config/garmin-backup/settings.json` |
| Accesso a Garmin | `~/.garminconnect/garmin_tokens.json` |

`~` è la tua cartella personale: su Windows `C:\Users\NOME`, su macOS `/Users/NOME`.

## Privacy e sicurezza

- La password va solo a Garmin e non viene salvata.
- `garmin_tokens.json` permette di entrare nel tuo account: **vale come una password, non condividerlo**. Per rimuovere l'accesso salvato, cancellalo.
- L'app risponde solo da questo computer (`127.0.0.1`) e non invia statistiche a nessuno.
- I file delle attività e il foglio Excel possono contenere posizione di partenza, che spesso è casa tua, frequenza cardiaca, peso ed età. Controllali prima di condividerli.

## Limiti verso Garmin

Per non sovraccaricare i server di Garmin, l'app:

- aspetta 4 secondi tra i download (2 a velocità normale);
- si ferma se Garmin risponde "troppe richieste" e non riprova per un'ora;
- si ferma dopo 5 errori di fila;
- non ripete da sola un accesso rifiutato.

Questo riduce il rischio di blocchi, ma non può escluderlo.

## Problemi comuni

| Problema | Soluzione |
|---|---|
| "La porta 8765 è occupata" | `./avvia.sh --port 8766` |
| Errore su `venv` al primo avvio | Installa `python3-venv`, cancella la cartella `.venv` e riprova |
| L'accesso smette di funzionare | Garmin può averlo cambiato: controlla se c'è una versione nuova di `garminconnect` e aggiornala in `requirements.txt` |
| Google Drive o Download non si vedono | Chromebook: condividi la cartella con Linux dall'app File. Windows e macOS: installa Google Drive per computer |
| "File Excel non aggiornato: non posso scriverlo" | Chiudi il file in Excel e riprova |
| Il programma pronto non si apre | Guarda `~/.local/share/garmin-backup/errori.log` e apri una segnalazione, dopo aver tolto eventuali dati personali |
| "Garmin ha chiesto di rallentare" | Aspetta il tempo indicato, senza insistere |

## Sviluppo

Server con la libreria standard di Python, interfaccia in HTML, CSS e JavaScript senza framework, indice SQLite.

| File | Compito |
|---|---|
| `app/server.py` | Server locale, impostazioni, accesso |
| `app/job.py` | Backup da Garmin Connect |
| `app/importer.py` | Importazione dello zip |
| `app/archive.py` | Nomi dei file, salvataggio, indice |
| `app/fitdata.py` | Lettura dei file FIT |
| `app/excel.py` | Foglio Excel |
| `app/browse.py` | Scelta delle cartelle |
| `app/fitprofile.py` | Componente FIT di Garmin |
| `app/system.py`, `app/window.py` | Differenze tra sistemi, finestrella dei programmi pronti |
| `app/demo.py` | Garmin finto per demo e test |
| `app/web/` | Interfaccia |

I test non contattano Garmin. Dopo il primo avvio:

    .venv/bin/python -m unittest

I programmi pronti si creano con `pacchetto/crea.py`. GitHub Actions li crea e li prova a ogni modifica, e li pubblica quando arriva un tag `v*` uguale alla versione in `app/__init__.py`.

In modalità demo, la password `errata` simula un accesso rifiutato, `limite` un blocco temporaneo e `mfa` la verifica in due passaggi (codice `123456`).

## Licenza

Codice con licenza [MIT](LICENSE). Il carattere Archivo ha licenza [SIL Open Font License](app/web/OFL-archivo.txt). Le dipendenze mantengono le proprie licenze, elencate in `LICENZE.txt` nelle release; `garmin-fit-sdk` è soggetto al FIT Protocol License Agreement di Garmin.
