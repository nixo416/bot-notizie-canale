# Pubblicazione notizie su Telegram

Workflow di GitHub Actions che legge feed RSS pubblici di testate italiane ed estere (rispettando robots.txt),
sceglie le notizie riprese da piu' testate, le riscrive in breve con un modello su Groq, le controlla
e le pubblica su un canale Telegram. Nessun articolo copiato, nessuna foto dei giornali.

Segreti: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL`, `GROQ_API_KEY`.
Variabili: `PUBBLICA` (on/off), `PAUSA_BREAKING` (on/off). Lo storico e il registro dei giri sono nel ramo `stato`.
