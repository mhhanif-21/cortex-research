# Rencana Setup Docker & Makefile untuk Paper Agent

Anda meminta untuk menyetel `docker-compose.yml` dan `Makefile` untuk proyek `paper_agent` yang mengadopsi pola dari proyek `specialmind` sebelumnya. Berdasarkan analisis saya, proyek ini menggunakan arsitektur hybrid (Supabase + MongoDB).

## Konteks yang Dipahami dari `specialmind`
Pada proyek `specialmind`:
- **Supabase** dijalankan secara terpisah menggunakan perintah `npx supabase start` di mesin lokal (tidak dimasukkan langsung ke dalam *service* `docker-compose.yml`).
- **MongoDB** dijalankan di dalam `docker-compose.yml` (menggunakan image `mongodb/mongodb-atlas-local`).
- **Backend** dijalankan di dalam Docker (dari folder `src/`).
- **Frontend** dijalankan di dalam Docker (dari folder `public/`).
- **Makefile** digunakan untuk mengotomatisasi perintah seperti `make up`, `make down`, yang di dalamnya mengeksekusi `npx supabase` dan `docker compose`.

## ❓ Open Questions (Mohon Konfirmasi)

Sebelum saya mengeksekusi pembuatan file, ada beberapa hal yang perlu saya pastikan agar setup ini benar-benar sesuai dengan kebutuhan `paper_agent`:

> [!WARNING]
> **1. Komponen Services di Docker**
> Di proyek `specialmind` terdapat service `backend` dan `frontend` di dalam Docker. Apakah di proyek `paper_agent` ini Anda juga akan menjalankan **keduanya (frontend & backend)** di dalam Docker dengan folder yang sudah dibuat (`src/` untuk backend, `public/` untuk frontend)? Ataukah Anda ingin setup Docker ini *hanya* untuk database (MongoDB) saja?

> [!IMPORTANT]
> **2. Menjalankan Supabase**
> Apakah Anda ingin tetap mempertahankan pola `specialmind` dimana Supabase dijalankan dengan `npx supabase start` (diatur lewat Makefile), atau Anda ingin mengemas seluruh instance Supabase lokal ke dalam file `docker-compose.yml` yang sama? (Direkomendasikan menggunakan pola `specialmind` yaitu via CLI `npx supabase start` karena jauh lebih mudah di-manage).

> [!TIP]
> **3. Port dan Framework**
> Jika backend menggunakan FastAPI (Python) dan frontend menggunakan Vite/Next.js, apakah port default 8000 (Backend) dan 5173/3000 (Frontend) bisa saya gunakan?

## Proposed Changes

Jika Anda setuju dengan pendekatan seperti `specialmind`, saya akan mengisi file:

### 1. `docker-compose.yml`
```yaml
services:
  mongodb:
    image: mongodb/mongodb-atlas-local:8.0.16
    container_name: paperagent-mongodb
    ports:
      - "27017:27017"
    environment:
      - MONGO_INITDB_ROOT_USERNAME=${MONGO_USER:-admin}
      - MONGO_INITDB_ROOT_PASSWORD=${MONGO_PASSWORD:-password}
    volumes:
      - mongodb_data:/data/db
    networks:
      - paperagent-net

  backend:
    build:
      context: ./src
      target: development
    container_name: paperagent-backend
    ports:
      - "8000:8000"
    environment:
      - MONGO_URL=mongodb://mongodb:27017/
      - SUPABASE_URL=http://host.docker.internal:54321
      - SUPABASE_KEY=${SUPABASE_KEY}
    volumes:
      - ./src:/app
    networks:
      - paperagent-net
    depends_on:
      - mongodb

  frontend:
    build:
      context: ./public
      target: development
    container_name: paperagent-frontend
    ports:
      - "5173:5173"
    environment:
      - VITE_API_URL=http://localhost:8000
    volumes:
      - ./public:/app
      - /app/node_modules
    networks:
      - paperagent-net
    depends_on:
      - backend

volumes:
  mongodb_data:

networks:
  paperagent-net:
    driver: bridge
```

### 2. `Makefile`
```makefile
.PHONY: up build down clean

# Menyalakan Supabase lalu menyalakan Docker (tanpa build ulang)
up:
	npx supabase start
	docker compose up

# Menyalakan Supabase lalu menyalakan Docker (dengan build ulang image)
build:
	npx supabase start
	docker compose build --no-cache

# Mematikan Docker dengan bersih lalu mematikan Supabase
down:
	docker compose down
	npx supabase stop

# Mematikan semua dan menghapus data (HATI-HATI: Data database akan hilang!)
clean:
	docker compose down -v
	npx supabase stop
```

### 3. `.env`
Template file `.env` untuk kredensial dasar MongoDB dan Supabase.
