# Test Fixtures

## Convention
- **Synthetic Only:** Never include production data or PII in this directory. All data must be synthetic and clearly identifiable as test data.
- **Provenance:** Data here represents the exact schema shapes derived from domain requirements. 
- **Structure:** Use JSON or CSV files that can be loaded predictably into an ephemeral database.
- **Safety:** Do not include real user emails, real credentials, or live production UUIDs.
- **Hash/Provenance:** Any large fixture sets should include a header or manifest describing their origin (e.g. `synthetic-v1`).
