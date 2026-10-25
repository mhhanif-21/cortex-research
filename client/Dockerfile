# Menjalankan test Flutter dengan dependency yang dikunci dan tanpa konfigurasi release.
FROM ghcr.io/cirruslabs/flutter:3.35.2 AS sdk

WORKDIR /app

FROM sdk AS test

COPY pubspec.yaml pubspec.lock ./
RUN flutter pub get --enforce-lockfile

COPY . .

CMD ["flutter", "test", "--reporter", "expanded"]
