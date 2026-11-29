-- Written by: secrets.
-- The secrets store (M12): one row per credential, encrypted with AES-256-GCM under the key the
-- stack writes to the platform-secrets volume. ciphertext is the 12-byte nonce, then the
-- encrypted value with its tag; the name is the associated data, so a row copied under
-- another name doesn't decrypt.
CREATE TABLE secrets (
    name       text PRIMARY KEY,
    ciphertext bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
