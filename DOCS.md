# MEGA Manager

Interfaccia web (nel menu laterale di Home Assistant) per usare MEGA.nz:

- **Sfoglia**: esplora le cartelle di MEGA, scarica file o cartelle intere, carica file/cartelle da Home Assistant, crea/rinomina/elimina, link pubblici.
- **Backup**: carica su MEGA i backup `.tar` di Home Assistant con controllo periodico e rotazione (tiene gli ultimi N).
- **Sincronizza**: copia automatica MEGA → Home Assistant oppure Home Assistant → MEGA (solo file mancanti, non cancella mai).
- **Attività**: avanzamento, log e annullamento.
- **Impostazioni**: email e password MEGA, prova del login.

Cartelle accessibili: `/media`, `/share`, `/backup`.

Note: libreria MEGA non ufficiale (mega.py); niente autenticazione a due fattori; la password è salvata in chiaro nei dati privati dell'add-on.
