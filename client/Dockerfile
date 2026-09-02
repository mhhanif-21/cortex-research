# Purpose: run the Flutter client tests in an isolated, reproducible container.
# Boundary: this image is test-only; it does not represent a mobile release image.
FROM ghcr.io/cirruslabs/flutter:3.35.2

WORKDIR /app

COPY pubspec.yaml ./
RUN flutter pub get

COPY . .

CMD ["flutter", "test", "--reporter", "expanded"]
