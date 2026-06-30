-- AlterTable: template_versions — add profile routing fields
ALTER TABLE "template_versions" ADD COLUMN "profile_id" TEXT;
ALTER TABLE "template_versions" ADD COLUMN "profile_version" TEXT;
ALTER TABLE "template_versions" ADD COLUMN "content_schema" TEXT;
ALTER TABLE "template_versions" ADD COLUMN "renderer_id" TEXT;
ALTER TABLE "template_versions" ADD COLUMN "capability" JSONB;

-- AlterTable: report_jobs — add profile routing and v2 input fields
ALTER TABLE "report_jobs" ADD COLUMN "profile_id" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "profile_version" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "content_schema" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "renderer_id" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "job_inputs" JSONB;
ALTER TABLE "report_jobs" ADD COLUMN "requirements_snapshot" JSONB;

-- Data migration: backfill existing Fix-JLK report jobs
-- Existing jobs used the efficacy-v1 template with fix-jlk-patient-questionnaire profile
UPDATE "report_jobs"
SET
  "profile_id" = 'fix-jlk-patient-questionnaire',
  "profile_version" = '1.0.0',
  "content_schema" = 'fix-jlk-content-v1',
  "renderer_id" = 'fix-jlk-efficacy-docx-v1',
  "job_inputs" = jsonb_build_object(
    'key_issue_question_refs', to_jsonb("key_issue_question_refs")
  ),
  "requirements_snapshot" = '{}'::jsonb
WHERE "profile_id" IS NULL;

-- Note: existing key_issue_question_refs column is preserved for backward compatibility.
-- It will be evaluated for removal after a stable release cycle.
