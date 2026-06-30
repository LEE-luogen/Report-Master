-- Backfill template_versions routing fields for existing published versions.
-- This ensures every published template version has explicit profile/renderer/capability,
-- so the Worker and template-service no longer need a silent efficacy-v1 fallback.

-- 1) Backfill efficacy-v1 template version (the default built-in template)
UPDATE "template_versions"
SET
  "profile_id"      = 'fix-jlk-patient-questionnaire',
  "profile_version" = '1.0.0',
  "content_schema"  = 'fix-jlk-content-v1',
  "renderer_id"     = 'fix-jlk-efficacy-docx-v1',
  "capability"      = jsonb_build_object(
    'template_id',           'efficacy-v1',
    'template_version',      '1.0.0',
    'accepts', jsonb_build_object(
      'profile_id',            'fix-jlk-patient-questionnaire',
      'profile_version_range', '>=1.0.0,<2.0.0',
      'content_schema',        'fix-jlk-content-v1'
    ),
    'renderer_id',           'fix-jlk-efficacy-docx-v1',
    'required_fields',       jsonb_build_array(
      'overview', 'background', 'objectives',
      'dimensions', 'dimensions.questions.table',
      'dimensions.questions.insights',
      'summary.overall', 'summary.strengths',
      'summary.gaps', 'summary.recommendations',
      'summary.outlook', 'key_issue_items', 'attachments'
    ),
    'required_content_paths', jsonb_build_array(
      '/content/overview', '/content/background', '/content/objectives',
      '/content/dimensions', '/content/summary'
    ),
    'input_requirements',    jsonb_build_array(
      jsonb_build_object(
        'key',       'key_issue_question_refs',
        'type',      'question_refs',
        'required',  true,
        'min_items', 2,
        'max_items', 2
      )
    ),
    'supported_chart_types', jsonb_build_array('pie', 'bar'),
    'required_template_parts', jsonb_build_array(
      'cover_textboxes', 'prototype_library', 'dimension_repeat_anchor'
    ),
    'description', 'Fix-JLK 患者问卷报告模板；基于 efficacy-v1 渲染器'
  )
WHERE "profile_id" IS NULL
  AND ("file_url" LIKE '%efficacy%' OR "manifest" IS NULL OR "manifest"::text LIKE '%efficacy%');

-- 2) Catch any other published template versions that still lack routing fields
--    (generic fallback — assign fix-jlk profile as the default).
--    In practice this should only match rows that were created before this migration.
UPDATE "template_versions"
SET
  "profile_id"      = 'fix-jlk-patient-questionnaire',
  "profile_version" = '1.0.0',
  "content_schema"  = 'fix-jlk-content-v1',
  "renderer_id"     = 'fix-jlk-efficacy-docx-v1'
WHERE "profile_id" IS NULL
  AND "status" = 'published';
