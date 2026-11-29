# KlirosManager

Manage your PDF and MusicXML files. Save, sort, and search your music efficiently and quickly with a variety of tags to quickly locate the music you're looking for!

Kliros Manager aims to create a platform to manage sheet music - sorting them into collections, detecting duplicate uploads, autocompleting metadata, and allowing minor edits from the comfort of your browser. The platform will provide a public library of free scores in the public domain but also allow users to keep scores in a private collection. Finally, the platform will provide the ability for directors to assemble private binders of music which can be shared with external users for use during rehearsals or services.

Read more: [About](about/README.md)

## Dev stuff

Shared notes for contributors and AI coding agents are kept in [AGENTS.md](AGENTS.md). Add durable lessons there or to the relevant README so they are checked in.

### Frontend

The Vue/Quasar UI is in [frontend/](frontend/). From that directory, run `npm install` and `npm run dev` to start it locally, or `npm run build` to build it. The development server proxies `/api` requests to Flask on port 5000. See the [frontend README](frontend/README.md) for more commands.

### Server

The Flask app is in [server/](server/). It serves its own vanilla JavaScript UI as well as the `/api/*` routes. See the [server README](server/README.md) for setup, local run instructions, and tests.

### Design

Design docs are stored in [about/](about/).
