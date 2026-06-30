-- Phase 7-8: add draft_content_url + draft_format columns for v2 (JSON) drafts.
--
-- Backfill historical draft_markdown_url values into draft_content_url with
-- format='markdown' so legacy completed tasks remain readable. New v2 tasks
-- write draft_content_url + draft_format='json'. Historical completed tasks
-- are not re-generated; their draft_markdown_url stays populated for
-- traceability.

ALTER TABLE "report_jobs"
  ADD COLUMN "draft_content_url" TEXT,
  ADD COLUMN "draft_format" TEXT;

-- Backfill: copy existing markdown URLs into the new column and stamp the
-- format. Historical jobs without a draft (e.g. legacy v0) stay null.
UPDATE "report_jobs"
SET
  "draft_content_url" = "draft_markdown_url",
  "draft_format" = CASE
    WHEN "draft_markdown_url" IS NOT NULL THEN 'markdown'
    ELSE NULL
  END
WHERE "draft_content_url" IS NULL;
