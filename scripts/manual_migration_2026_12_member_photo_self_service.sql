-- Members may upload their own profile photo once. Admins can continue to
-- replace or remove it; admin actions never restore member upload access.
ALTER TABLE members
    ADD COLUMN IF NOT EXISTS self_photo_upload_used BOOLEAN;

-- Existing photos count as an already-used self-service opportunity so
-- removing one administratively cannot accidentally grant a second upload.
-- NULL is the migration marker: later reruns won't consume a newly granted
-- one-time permission after an administrator uploads or removes a photo.
UPDATE members
SET self_photo_upload_used = TRUE
WHERE self_photo_upload_used IS NULL
  AND photo_url IS NOT NULL;

UPDATE members
SET self_photo_upload_used = FALSE
WHERE self_photo_upload_used IS NULL;

ALTER TABLE members
    ALTER COLUMN self_photo_upload_used SET DEFAULT FALSE,
    ALTER COLUMN self_photo_upload_used SET NOT NULL;
