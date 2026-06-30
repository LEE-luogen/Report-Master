-- Add seven fixed themes for Kangcai profile
-- These themes are specific to the jiangsu-kangcai-patient-questionnaire profile

INSERT INTO report_themes (id, name, description, status, created_at, updated_at)
VALUES
  ('kangcai-theme-01', '心达康胶囊患者用药体验调研', '心达康胶囊患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-02', '复方丹参滴丸患者用药体验调研', '复方丹参滴丸患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-03', '脑心通胶囊患者用药体验调研', '脑心通胶囊患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-04', '通心络胶囊患者用药体验调研', '通心络胶囊患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-05', '麝香保心丸患者用药体验调研', '麝香保心丸患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-06', '步长脑心通患者用药体验调研', '步长脑心通患者用药体验与满意度调研主题', 'active', NOW(), NOW()),
  ('kangcai-theme-07', '天士力复方丹参患者用药体验调研', '天士力复方丹参患者用药体验与满意度调研主题', 'active', NOW(), NOW())
ON CONFLICT (id) DO NOTHING;
