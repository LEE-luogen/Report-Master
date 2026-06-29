"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  FileSpreadsheet,
  Info,
  RotateCcw,
} from "lucide-react";

import {
  Button,
  FormField,
  Notice,
  Select,
  Stepper,
  TextInput,
  UploadZone,
  cn,
  type StepItem,
  type UploadStatus,
} from "@/components/ui";

// ───────────────────────────── 数据模型 ─────────────────────────────

interface Theme {
  id: string;
  name: string;
  description: string | null;
  productId: string | null;
}

interface Product {
  id: string;
  name: string;
  alias: string | null;
  defaultThemeId: string | null;
}

interface TemplateVersion {
  id: string;
  version: number;
  status: string;
}

interface Template {
  id: string;
  name: string;
  description: string | null;
  versions: TemplateVersion[];
}

interface Options {
  themes: Theme[];
  products: Product[];
}

interface QuestionOption {
  label: string;
  text: string;
  count: string | number;
  pct: string;
}

interface QuestionItem {
  number: number;
  question: string;
  options: QuestionOption[];
  total?: string | number | null;
}

// 行政区划（保留与原版一致）
const REGION_OPTIONS = [
  "北京市", "天津市", "上海市", "重庆市",
  "河北省", "山西省", "辽宁省", "吉林省", "黑龙江省",
  "江苏省", "浙江省", "安徽省", "福建省", "江西省",
  "山东省", "河南省", "湖北省", "湖南省", "广东省",
  "海南省", "四川省", "贵州省", "云南省", "陕西省",
  "甘肃省", "青海省", "台湾省",
  "内蒙古自治区", "广西壮族自治区", "西藏自治区",
  "宁夏回族自治区", "新疆维吾尔自治区",
  "香港特别行政区", "澳门特别行政区",
];

function formatDate(d: Date): string {
  const y = d.getFullYear();
  const m = (d.getMonth() + 1).toString().padStart(2, "0");
  const day = d.getDate().toString().padStart(2, "0");
  return `${y}年${m}月${day}日`;
}

function buildSurveyPeriod(start: string, end: string): string {
  if (!start || !end) return "";
  const s = new Date(start);
  const e = new Date(end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return "";
  return `${formatDate(s)}-${formatDate(e)}`;
}

const STEPS: StepItem[] = [
  { key: "basic", label: "基础信息" },
  { key: "source", label: "上传问卷" },
  { key: "key_issue", label: "选择重点问题" },
  { key: "template", label: "选择模板" },
  { key: "confirm", label: "确认生成" },
];

function questionKeyFromNumber(n: number): string {
  return `q${n.toString().padStart(2, "0")}`;
}

// ─────────────────────────── 草稿持久化 ───────────────────────────

const DRAFT_USER_ID = "dev-system-user";
const DRAFT_STORAGE_KEY = `report-master:new-report-draft:v1:${DRAFT_USER_ID}`;
const DRAFT_TTL_MS = 7 * 24 * 60 * 60 * 1000;

interface DraftPayloadV1 {
  v: 1;
  savedAt: number;
  step: number;
  productId: string;
  themeId: string;
  region: string;
  surveyStart: string;
  surveyEnd: string;
  serviceUnit: string;
  dataSourceId: string | null;
  dataSourceName: string | null;
  selectedQuestionNumbers: number[];
  templateVersionId: string;
}

function readDraft(): DraftPayloadV1 | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DraftPayloadV1;
    if (!parsed || parsed.v !== 1 || typeof parsed.savedAt !== "number") return null;
    if (Date.now() - parsed.savedAt > DRAFT_TTL_MS) {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeDraft(payload: Omit<DraftPayloadV1, "v" | "savedAt">) {
  if (typeof window === "undefined") return;
  const data: DraftPayloadV1 = { v: 1, savedAt: Date.now(), ...payload };
  try {
    window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(data));
  } catch {}
}

function clearDraft() {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(DRAFT_STORAGE_KEY);
  } catch {}
}

function isDraftMeaningful(d: Omit<DraftPayloadV1, "v" | "savedAt">): boolean {
  return Boolean(
    d.productId ||
      d.themeId ||
      d.region ||
      d.surveyStart ||
      d.surveyEnd ||
      d.dataSourceId ||
      d.templateVersionId ||
      (d.selectedQuestionNumbers && d.selectedQuestionNumbers.length > 0),
  );
}

// ──────────────────────────── 主组件 ────────────────────────────

export default function NewReportWizard() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [options, setOptions] = useState<Options | null>(null);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [themeId, setThemeId] = useState("");
  const [productId, setProductId] = useState("");
  const [region, setRegion] = useState("");
  const [surveyStart, setSurveyStart] = useState("");
  const [surveyEnd, setSurveyEnd] = useState("");
  const surveyPeriod = buildSurveyPeriod(surveyStart, surveyEnd);
  const [dataSourceId, setDataSourceId] = useState<string | null>(null);
  const [dataSourceName, setDataSourceName] = useState<string | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [loadingQuestions, setLoadingQuestions] = useState(false);
  const [selectedQuestionNumbers, setSelectedQuestionNumbers] = useState<number[]>([]);
  const [templateVersionId, setTemplateVersionId] = useState("");
  const [serviceUnit, setServiceUnit] = useState("北京玖麟空科技有限公司");
  const [uploading, setUploading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [replaceFlash, setReplaceFlash] = useState<number | null>(null);

  const [draftRestored, setDraftRestored] = useState(false);
  const [draftNotices, setDraftNotices] = useState<string[]>([]);
  const draftHydratedRef = useRef(false);
  const restoredDataSourceIdRef = useRef<string | null>(null);
  const restoredSelectionsRef = useRef<number[]>([]);

  const loadQuestions = useCallback(async (id: string) => {
    setLoadingQuestions(true);
    setError(null);
    try {
      const res = await fetch(`/api/data-sources/${id}/questions`);
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error?.message || "问卷解析失败");
      }
      const list: QuestionItem[] = data.data?.questionnaire?.questions ?? [];
      setQuestions(list);
      setSelectedQuestionNumbers(list.slice(0, 2).map((q) => q.number));
    } catch (err) {
      setError(err instanceof Error ? err.message : "问卷解析失败");
      setQuestions([]);
      setSelectedQuestionNumbers([]);
    } finally {
      setLoadingQuestions(false);
    }
  }, []);

  useEffect(() => {
    const draft = readDraft();
    if (draft) {
      setStep(Math.max(0, Math.min(STEPS.length - 1, draft.step ?? 0)));
      setProductId(draft.productId ?? "");
      setThemeId(draft.themeId ?? "");
      setRegion(draft.region ?? "");
      setSurveyStart(draft.surveyStart ?? "");
      setSurveyEnd(draft.surveyEnd ?? "");
      if (draft.serviceUnit) setServiceUnit(draft.serviceUnit);
      setDataSourceId(draft.dataSourceId ?? null);
      setDataSourceName(draft.dataSourceName ?? null);
      setTemplateVersionId(draft.templateVersionId ?? "");
      restoredDataSourceIdRef.current = draft.dataSourceId ?? null;
      restoredSelectionsRef.current = Array.isArray(draft.selectedQuestionNumbers)
        ? draft.selectedQuestionNumbers
        : [];
      if (isDraftMeaningful(draft)) setDraftRestored(true);
    }
    draftHydratedRef.current = true;

    fetch("/api/options")
      .then((r) => {
        if (!r.ok) throw new Error(`options ${r.status}`);
        return r.json();
      })
      .then((d) => setOptions(d.data))
      .catch((err) => setError(err instanceof Error ? err.message : "加载选项失败"));
    fetch("/api/templates/published")
      .then((r) => r.json())
      .then((d) => setTemplates(d.data?.templates ?? []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const restoredId = restoredDataSourceIdRef.current;
    if (!restoredId) return;
    restoredDataSourceIdRef.current = null;
    (async () => {
      setLoadingQuestions(true);
      setError(null);
      try {
        const res = await fetch(`/api/data-sources/${restoredId}/questions`);
        const data = await res.json();
        if (!res.ok) throw new Error(data.error?.message || "数据源已失效");
        const list: QuestionItem[] = data.data?.questionnaire?.questions ?? [];
        setQuestions(list);
        const restoredSelections = restoredSelectionsRef.current;
        const validNumbers = new Set(list.map((q) => q.number));
        const kept = restoredSelections.filter((n) => validNumbers.has(n));
        if (kept.length > 0) {
          setSelectedQuestionNumbers(kept);
        } else if (list.length > 0) {
          setSelectedQuestionNumbers(list.slice(0, 2).map((q) => q.number));
        } else {
          setSelectedQuestionNumbers([]);
        }
        if (kept.length !== restoredSelections.length) {
          setDraftNotices((prev) => [
            ...prev,
            "上次选择的部分重点问题不在当前问卷中，已自动调整为可用题目。",
          ]);
        }
      } catch (err) {
        setDataSourceId(null);
        setDataSourceName(null);
        setQuestions([]);
        setSelectedQuestionNumbers([]);
        setDraftNotices((prev) => [
          ...prev,
          `上次上传的问卷已失效（${err instanceof Error ? err.message : "数据源不可用"}），请重新上传。`,
        ]);
      } finally {
        setLoadingQuestions(false);
      }
    })();
  }, []);

  useEffect(() => {
    if (!options) return;
    if (productId) {
      const product = options.products.find((p) => p.id === productId);
      if (!product) {
        setProductId("");
        setThemeId("");
        setDraftNotices((prev) => [...prev, "上次选择的品种已不存在，请重新选择。"]);
        return;
      }
    }
    if (themeId) {
      const theme = options.themes.find((t) => t.id === themeId);
      const themeBelongsToProduct =
        !!theme && (!productId || theme.productId === productId);
      if (!theme || !themeBelongsToProduct) {
        setThemeId("");
        setDraftNotices((prev) => [...prev, "上次选择的主题已不可用，请重新选择。"]);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options]);

  useEffect(() => {
    if (templates.length === 0) return;
    if (!templateVersionId) return;
    const exists = templates.some((t) => t.versions.some((v) => v.id === templateVersionId));
    if (!exists) {
      setTemplateVersionId("");
      setDraftNotices((prev) => [...prev, "上次选择的模板版本已不可用，请重新选择。"]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [templates]);

  useEffect(() => {
    if (!options) return;
    if (!productId) {
      if (themeId) setThemeId("");
      return;
    }
    const product = options.products.find((p) => p.id === productId);
    const currentTheme = options.themes.find((t) => t.id === themeId);
    const themeBelongsToProduct = currentTheme && currentTheme.productId === productId;
    if (!themeBelongsToProduct) {
      setThemeId(product?.defaultThemeId ?? "");
    }
  }, [productId, options, themeId]);

  useEffect(() => {
    if (!draftHydratedRef.current) return;
    const payload: Omit<DraftPayloadV1, "v" | "savedAt"> = {
      step,
      productId,
      themeId,
      region,
      surveyStart,
      surveyEnd,
      serviceUnit,
      dataSourceId,
      dataSourceName,
      selectedQuestionNumbers,
      templateVersionId,
    };
    const handle = window.setTimeout(() => {
      if (isDraftMeaningful(payload)) {
        writeDraft(payload);
      } else {
        clearDraft();
      }
    }, 300);
    return () => window.clearTimeout(handle);
  }, [
    step,
    productId,
    themeId,
    region,
    surveyStart,
    surveyEnd,
    serviceUnit,
    dataSourceId,
    dataSourceName,
    selectedQuestionNumbers,
    templateVersionId,
  ]);

  const availableThemes = (() => {
    if (!options) return [];
    if (!productId) return [];
    return options.themes.filter((t) => t.productId === productId);
  })();

  const handleFileUpload = useCallback(
    async (file: File) => {
      if (!file.name.toLowerCase().endsWith(".xlsx")) {
        setUploadError("仅支持 .xlsx 格式的问卷选项统计文件");
        return;
      }
      setUploadError(null);
      setUploading(true);
      setError(null);
      try {
        const buffer = await file.arrayBuffer();
        const base64 = btoa(
          new Uint8Array(buffer).reduce(
            (data, byte) => data + String.fromCharCode(byte),
            "",
          ),
        );
        const res = await fetch("/api/data-sources", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            original_filename: file.name,
            file_base64: base64,
          }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error?.message || "上传失败");
        setDataSourceId(data.data.id);
        setDataSourceName(file.name);
        await loadQuestions(data.data.id);
      } catch (err) {
        setUploadError(err instanceof Error ? err.message : "上传失败");
      } finally {
        setUploading(false);
      }
    },
    [loadQuestions],
  );

  const toggleQuestion = (n: number) => {
    setSelectedQuestionNumbers((prev) => {
      if (prev.includes(n)) {
        return prev.filter((v) => v !== n);
      }
      if (prev.length >= 2) {
        const oldest = prev[0];
        setReplaceFlash(oldest);
        window.setTimeout(() => setReplaceFlash(null), 1200);
        return [...prev.slice(1), n];
      }
      return [...prev, n];
    });
  };

  const handleSubmit = useCallback(async () => {
    setSubmitting(true);
    setError(null);
    try {
      const refs = selectedQuestionNumbers
        .slice()
        .sort((a, b) => a - b)
        .map(questionKeyFromNumber);

      const res = await fetch("/api/report-jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contract_version: "report-job-input-v1",
          theme_id: themeId,
          product_id: productId,
          template_version_id: templateVersionId,
          data_source_id: dataSourceId,
          region,
          survey_period: surveyPeriod,
          key_issue_question_refs: refs,
          service_unit: serviceUnit,
          output_format: "docx",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || "创建失败");
      clearDraft();
      router.push(`/reports/${data.data.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败");
      setSubmitting(false);
    }
  }, [
    themeId,
    productId,
    templateVersionId,
    dataSourceId,
    region,
    surveyPeriod,
    selectedQuestionNumbers,
    serviceUnit,
    router,
  ]);

  const handleDiscardDraft = useCallback(() => {
    clearDraft();
    setDraftRestored(false);
    setDraftNotices([]);
    setStep(0);
    setProductId("");
    setThemeId("");
    setRegion("");
    setSurveyStart("");
    setSurveyEnd("");
    setServiceUnit("北京玖麟空科技有限公司");
    setDataSourceId(null);
    setDataSourceName(null);
    setQuestions([]);
    setSelectedQuestionNumbers([]);
    setTemplateVersionId("");
    setError(null);
    setUploadError(null);
  }, []);

  const canNext = () => {
    switch (step) {
      case 0:
        return Boolean(
          themeId && productId && region && surveyStart && surveyEnd && surveyStart <= surveyEnd,
        );
      case 1:
        return Boolean(dataSourceId) && !loadingQuestions && questions.length > 0;
      case 2:
        return selectedQuestionNumbers.length === 2;
      case 3:
        return Boolean(templateVersionId);
      case 4:
        return true;
      default:
        return false;
    }
  };

  const selectedProduct = options?.products.find((p) => p.id === productId);
  const selectedTheme = options?.themes.find((t) => t.id === themeId);
  const selectedTemplate = templates.find((t) =>
    t.versions.some((v) => v.id === templateVersionId),
  );
  const selectedTemplateVersion = selectedTemplate?.versions.find(
    (v) => v.id === templateVersionId,
  );

  const uploadStatus: UploadStatus = uploading
    ? "uploading"
    : loadingQuestions
      ? "parsing"
      : dataSourceId
        ? "success"
        : uploadError
          ? "format-error"
          : "idle";

  return (
    <div className="flex flex-col gap-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--ink)]">
            生成报告
          </h1>
          <p className="mt-1.5 text-sm text-[var(--ink-3)]">
            按五步向导提交任务，生成状态实时可查
          </p>
        </div>
      </div>

      {draftRestored && (
        <Notice
          tone="info"
          title="已恢复上次未完成的内容"
          action={
            <Button variant="secondary" size="sm" onClick={handleDiscardDraft}>
              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
              清空并重新填写
            </Button>
          }
        >
          {draftNotices.length > 0 && (
            <ul className="mt-1 list-disc pl-4 text-xs">
              {draftNotices.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
        </Notice>
      )}

      <Stepper steps={STEPS} current={step} onJumpTo={(i) => i < step && setStep(i)} />

      {error && (
        <Notice tone="danger" title="提交失败">
          {error}
        </Notice>
      )}

      <div className="grid gap-6 xl:grid-cols-[1fr_300px]">
        <div className="rounded-xl border border-[var(--border)] bg-white p-6 sm:p-8">
          {step === 0 && (
            <Step0Basic
              options={options}
              productId={productId}
              setProductId={setProductId}
              themeId={themeId}
              setThemeId={setThemeId}
              availableThemes={availableThemes}
              region={region}
              setRegion={setRegion}
              surveyStart={surveyStart}
              setSurveyStart={setSurveyStart}
              surveyEnd={surveyEnd}
              setSurveyEnd={setSurveyEnd}
              serviceUnit={serviceUnit}
              setServiceUnit={setServiceUnit}
            />
          )}
          {step === 1 && (
            <Step1Upload
              status={uploadStatus}
              filename={dataSourceName}
              questions={questions}
              onUpload={handleFileUpload}
              onReset={() => {
                setDataSourceId(null);
                setDataSourceName(null);
                setQuestions([]);
                setSelectedQuestionNumbers([]);
                setUploadError(null);
              }}
              uploadError={uploadError}
              loadingQuestions={loadingQuestions}
            />
          )}
          {step === 2 && (
            <Step2Questions
              questions={questions}
              selected={selectedQuestionNumbers}
              onToggle={toggleQuestion}
              replaceFlash={replaceFlash}
            />
          )}
          {step === 3 && (
            <Step3Templates
              templates={templates}
              templateVersionId={templateVersionId}
              onSelect={setTemplateVersionId}
            />
          )}
          {step === 4 && (
            <Step4Confirm
              productName={selectedProduct?.name ?? "-"}
              themeName={selectedTheme?.name ?? "-"}
              region={region}
              surveyPeriod={surveyPeriod}
              dataSourceName={dataSourceName}
              templateName={selectedTemplate?.name ?? "-"}
              templateVersion={selectedTemplateVersion?.version ?? null}
              serviceUnit={serviceUnit}
              selectedQuestions={selectedQuestionNumbers
                .slice()
                .sort((a, b) => a - b)
                .map((n) => ({
                  number: n,
                  question: questions.find((q) => q.number === n)?.question ?? "",
                }))}
            />
          )}
        </div>

        <aside className="hidden xl:block">
          <div className="sticky top-20 rounded-xl border border-[var(--border)] bg-white p-5">
            <div className="text-xs font-medium uppercase tracking-wide text-[var(--ink-4)]">
              当前进度
            </div>
            <SummaryRows
              rows={[
                ["品种", selectedProduct?.name],
                ["主题", selectedTheme?.name],
                ["地区", region || undefined],
                ["调研时间", surveyPeriod || undefined],
                ["问卷", dataSourceName || undefined],
                [
                  "重点问题",
                  selectedQuestionNumbers.length > 0
                    ? `已选 ${selectedQuestionNumbers.length} / 2`
                    : undefined,
                ],
                [
                  "模板",
                  selectedTemplate
                    ? `${selectedTemplate.name}（v${selectedTemplateVersion?.version ?? "-"}）`
                    : undefined,
                ],
                ["服务商", serviceUnit || undefined],
              ]}
            />
          </div>
        </aside>
      </div>

      <div className="sticky bottom-0 -mx-4 flex items-center justify-between gap-3 border-t border-[var(--border)] bg-white/95 px-4 py-3 backdrop-blur sm:-mx-6 sm:px-6 xl:static xl:mx-0 xl:border-0 xl:bg-transparent xl:px-0 xl:backdrop-blur-none">
        <Button
          variant="secondary"
          onClick={() => setStep(Math.max(0, step - 1))}
          disabled={step === 0}
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
          上一步
        </Button>

        {step < STEPS.length - 1 ? (
          <Button onClick={() => setStep(step + 1)} disabled={!canNext()}>
            下一步
            <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Button>
        ) : (
          <Button onClick={handleSubmit} disabled={submitting || !canNext()}>
            {submitting ? "提交中…" : "提交生成"}
          </Button>
        )}
      </div>
    </div>
  );
}

// ───────────────── Step 0：基础信息 ─────────────────
function Step0Basic({
  options,
  productId,
  setProductId,
  themeId,
  setThemeId,
  availableThemes,
  region,
  setRegion,
  surveyStart,
  setSurveyStart,
  surveyEnd,
  setSurveyEnd,
  serviceUnit,
  setServiceUnit,
}: {
  options: Options | null;
  productId: string;
  setProductId: (v: string) => void;
  themeId: string;
  setThemeId: (v: string) => void;
  availableThemes: Theme[];
  region: string;
  setRegion: (v: string) => void;
  surveyStart: string;
  setSurveyStart: (v: string) => void;
  surveyEnd: string;
  setSurveyEnd: (v: string) => void;
  serviceUnit: string;
  setServiceUnit: (v: string) => void;
}) {
  const dateInvalid = Boolean(surveyStart && surveyEnd && surveyStart > surveyEnd);
  return (
    <div className="flex flex-col gap-6">
      <SectionHeader title="基础信息" subtitle="先选择品种，主题会随品种联动。" />
      <div className="grid gap-5 sm:grid-cols-2">
        <FormField label="品种" htmlFor="product" required>
          <Select id="product" value={productId} onChange={(e) => setProductId(e.target.value)}>
            <option value="">请选择品种</option>
            {options?.products.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </FormField>

        <FormField
          label="报告主题"
          htmlFor="theme"
          required
          hint={!productId ? "请先选择品种" : undefined}
        >
          <Select
            id="theme"
            value={themeId}
            onChange={(e) => setThemeId(e.target.value)}
            disabled={!productId}
          >
            <option value="">{productId ? "请选择主题" : "请先选择品种"}</option>
            {availableThemes.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </Select>
          {productId && availableThemes.length === 0 && (
            <div className="text-xs text-[var(--warning)]">
              当前品种暂无可选主题，请联系管理员维护固定主题表。
            </div>
          )}
        </FormField>
      </div>

      <div className="grid gap-5 sm:grid-cols-2">
        <FormField label="地区" htmlFor="region" required>
          <Select id="region" value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">请选择地区</option>
            {REGION_OPTIONS.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </Select>
        </FormField>

        <FormField
          label="调研时间"
          required
          error={dateInvalid ? "结束日期不能早于开始日期" : undefined}
        >
          <div className="flex items-center gap-2">
            <TextInput
              type="date"
              value={surveyStart}
              onChange={(e) => setSurveyStart(e.target.value)}
              aria-label="调研开始日期"
            />
            <span aria-hidden className="text-xs text-[var(--ink-4)]">
              至
            </span>
            <TextInput
              type="date"
              value={surveyEnd}
              min={surveyStart || undefined}
              onChange={(e) => setSurveyEnd(e.target.value)}
              invalid={dateInvalid}
              aria-label="调研结束日期"
            />
          </div>
        </FormField>
      </div>

      <FormField label="服务商" htmlFor="service-unit">
        <TextInput
          id="service-unit"
          value={serviceUnit}
          onChange={(e) => setServiceUnit(e.target.value)}
        />
      </FormField>
    </div>
  );
}

// ───────────────── Step 1：上传问卷 ─────────────────
function Step1Upload({
  status,
  filename,
  questions,
  onUpload,
  onReset,
  uploadError,
  loadingQuestions,
}: {
  status: UploadStatus;
  filename: string | null;
  questions: QuestionItem[];
  onUpload: (f: File) => void;
  onReset: () => void;
  uploadError: string | null;
  loadingQuestions: boolean;
}) {
  return (
    <div className="flex flex-col gap-6">
      <SectionHeader
        title="上传问卷"
        subtitle="仅支持 .xlsx 格式的问卷选项统计文件，上传后会立即解析题目。"
      />

      <UploadZone
        accept=".xlsx"
        status={status}
        filename={filename}
        errorText={uploadError}
        primaryHint={
          <>
            点击或拖拽 <span className="font-medium">.xlsx</span> 问卷选项统计文件到此处
          </>
        }
        hint="格式要求详见下方说明"
        onFile={onUpload}
      />

      {status === "success" && (
        <div className="flex items-center justify-between rounded-lg border border-[var(--border)] bg-[var(--canvas)] px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[var(--brand-soft)] text-[var(--brand)]">
              <FileSpreadsheet className="h-4 w-4" aria-hidden />
            </div>
            <div>
              <div className="text-sm font-medium text-[var(--ink)]">{filename}</div>
              <div className="text-xs text-[var(--ink-3)]">
                {loadingQuestions
                  ? "正在解析题目…"
                  : `已识别 ${questions.length} 道题目`}
              </div>
            </div>
          </div>
          <Button variant="ghost" size="sm" onClick={onReset}>
            重新上传
          </Button>
        </div>
      )}

      <div className="rounded-lg border border-[var(--border)] bg-[var(--canvas)] px-4 py-3 text-xs leading-relaxed text-[var(--ink-3)]">
        <div className="flex items-center gap-1.5 font-medium text-[var(--ink-2)]">
          <Info className="h-3.5 w-3.5" aria-hidden />
          问卷格式要求（.xlsx）
        </div>
        <ul className="mt-1.5 list-disc space-y-0.5 pl-5">
          <li>首行：题目 | 选型 | A | B | C | D | E | … | 总计</li>
          <li>每题 3 行：题目文本 / 选项（A.xxx）/ 样本量 / 占比</li>
          <li>题目以 1.、2. 等编号开头；选项以 A.、B. 等编号开头</li>
        </ul>
      </div>
    </div>
  );
}

// ───────────────── Step 2：选择重点问题 ─────────────────
function Step2Questions({
  questions,
  selected,
  onToggle,
  replaceFlash,
}: {
  questions: QuestionItem[];
  selected: number[];
  onToggle: (n: number) => void;
  replaceFlash: number | null;
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionHeader
          title="选择 2 道重点问题"
          subtitle="重点问题将单独成章节，需要恰好选择两道。"
          className="!mb-0"
        />
        <span
          className={cn(
            "inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium",
            selected.length === 2
              ? "bg-[var(--success-soft)] text-[var(--success)]"
              : "bg-[var(--muted)] text-[var(--ink-3)]",
          )}
          aria-live="polite"
        >
          已选 {selected.length} / 2
        </span>
      </div>

      {questions.length === 0 ? (
        <div className="rounded-lg border border-dashed border-[var(--border)] bg-[var(--canvas)] px-4 py-10 text-center text-sm text-[var(--ink-4)]">
          问卷尚未解析出题目，请回到上一步重新上传。
        </div>
      ) : (
        <ul className="flex max-h-[480px] flex-col gap-2 overflow-y-auto pr-1">
          {questions.map((q) => {
            const checked = selected.includes(q.number);
            const sampleCount = q.total ?? "-";
            const isFlashing = replaceFlash === q.number;
            return (
              <li key={q.number}>
                <button
                  type="button"
                  onClick={() => onToggle(q.number)}
                  aria-pressed={checked}
                  className={cn(
                    "w-full rounded-lg border px-4 py-3 text-left transition-colors",
                    checked
                      ? "border-[var(--brand)] bg-[var(--brand-soft)]"
                      : "border-[var(--border)] bg-white hover:border-[var(--border-strong)]",
                    isFlashing && "animate-pulse",
                  )}
                >
                  <div className="flex items-start gap-3">
                    <span
                      aria-hidden
                      className={cn(
                        "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border",
                        checked
                          ? "border-[var(--brand)] bg-[var(--brand)] text-white"
                          : "border-[var(--ink-5)] bg-white",
                      )}
                    >
                      {checked && (
                        <svg
                          viewBox="0 0 16 16"
                          className="h-3 w-3"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                        >
                          <path strokeLinecap="round" strokeLinejoin="round" d="M3 8.5l3 3 7-7" />
                        </svg>
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium text-[var(--ink)]">
                        第 {q.number} 题 · {q.question}
                      </div>
                      <div className="mt-1 text-xs text-[var(--ink-3)]">
                        样本量 {sampleCount} · 选项 {q.options.length} 个
                      </div>
                      {q.options.length > 0 && (
                        <ul className="mt-2 grid grid-cols-1 gap-x-4 gap-y-0.5 text-xs text-[var(--ink-3)] sm:grid-cols-2">
                          {q.options.slice(0, 6).map((opt) => (
                            <li key={opt.label}>
                              {opt.label}. {opt.text}（{opt.count} · {opt.pct}）
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      <div className="text-xs text-[var(--ink-3)]">
        选择第三道时会自动替换最早选择的一道，并以闪烁高亮提示。
      </div>
    </div>
  );
}

// ───────────────── Step 3：选择模板 ─────────────────
function Step3Templates({
  templates,
  templateVersionId,
  onSelect,
}: {
  templates: Template[];
  templateVersionId: string;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="flex flex-col gap-6">
      <SectionHeader
        title="选择模板"
        subtitle="只显示已发布的模板及其已发布版本。"
      />

      {templates.length === 0 ? (
        <div className="rounded-lg border border-dashed border-[var(--border)] bg-[var(--canvas)] px-4 py-10 text-center">
          <div className="text-sm text-[var(--ink-2)]">暂无已发布模板</div>
          <div className="mt-1 text-xs text-[var(--ink-4)]">
            请先在「模板管理」中上传并发布模板。
          </div>
          <Link
            href="/templates"
            className="mt-3 inline-flex h-9 items-center gap-1.5 rounded-md border border-[var(--border)] bg-white px-3 text-sm font-medium text-[var(--ink-2)] hover:bg-[var(--muted-soft)]"
          >
            前往模板管理
            <ChevronRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </div>
      ) : (
        <ul className="flex flex-col gap-3">
          {templates.map((t) => (
            <li key={t.id}>
              <div className="rounded-lg border border-[var(--border)] bg-white p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-[var(--ink)]">{t.name}</div>
                    {t.description && (
                      <div className="mt-0.5 text-xs text-[var(--ink-3)]">{t.description}</div>
                    )}
                  </div>
                  <span className="shrink-0 rounded-full bg-[var(--muted)] px-2 py-0.5 text-xs text-[var(--ink-3)]">
                    {t.versions.length} 个已发布版本
                  </span>
                </div>
                <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                  {t.versions.map((v) => {
                    const checked = templateVersionId === v.id;
                    return (
                      <li key={v.id}>
                        <label
                          className={cn(
                            "flex cursor-pointer items-center justify-between gap-3 rounded-md border px-3 py-2 text-sm transition-colors",
                            checked
                              ? "border-[var(--brand)] bg-[var(--brand-soft)] text-[var(--brand-hover)]"
                              : "border-[var(--border)] bg-white hover:border-[var(--border-strong)]",
                          )}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="radio"
                              name="templateVersion"
                              value={v.id}
                              checked={checked}
                              onChange={() => onSelect(v.id)}
                              className="accent-[var(--brand)]"
                            />
                            <span>版本 v{v.version}</span>
                          </div>
                        </label>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ───────────────── Step 4：确认 ─────────────────
function Step4Confirm({
  productName,
  themeName,
  region,
  surveyPeriod,
  dataSourceName,
  templateName,
  templateVersion,
  serviceUnit,
  selectedQuestions,
}: {
  productName: string;
  themeName: string;
  region: string;
  surveyPeriod: string;
  dataSourceName: string | null;
  templateName: string;
  templateVersion: number | null;
  serviceUnit: string;
  selectedQuestions: { number: number; question: string }[];
}) {
  return (
    <div className="flex flex-col gap-6">
      <SectionHeader
        title="确认信息"
        subtitle="提交后任务进入队列异步生成，可在「报告记录」查看进度。"
      />
      <div className="rounded-lg border border-[var(--border)] bg-[var(--canvas)] p-4 sm:p-5">
        <SummaryRows
          rows={[
            ["品种", productName],
            ["主题", themeName],
            ["地区", region || "-"],
            ["调研时间", surveyPeriod || "-"],
            ["问卷", dataSourceName || "-"],
            [
              "模板",
              templateVersion ? `${templateName}（v${templateVersion}）` : templateName,
            ],
            ["服务商", serviceUnit || "-"],
          ]}
        />
        <div className="mt-3 border-t border-[var(--border)] pt-3">
          <div className="text-xs font-medium uppercase tracking-wide text-[var(--ink-4)]">
            重点问题
          </div>
          {selectedQuestions.length === 2 ? (
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm text-[var(--ink-2)]">
              {selectedQuestions.map((q) => (
                <li key={q.number}>
                  第 {q.number} 题 · {q.question || "（题目缺失）"}
                </li>
              ))}
            </ol>
          ) : (
            <div className="mt-2 text-sm text-[var(--danger)]">
              重点问题不足两道，请回到上一步重新选择。
            </div>
          )}
        </div>
      </div>
      <Notice tone="info">
        提交后将固定使用 contract_version=report-job-input-v1 和 output_format=docx。
      </Notice>
    </div>
  );
}

// ───────────────── helpers ─────────────────
function SectionHeader({
  title,
  subtitle,
  className,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("mb-1", className)}>
      <div className="text-lg font-semibold text-[var(--ink)]">{title}</div>
      {subtitle && (
        <div className="mt-1 text-sm text-[var(--ink-3)]">{subtitle}</div>
      )}
    </div>
  );
}

function SummaryRows({
  rows,
}: {
  rows: [string, React.ReactNode | undefined][];
}) {
  return (
    <dl className="mt-3 flex flex-col gap-2 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-start justify-between gap-3">
          <dt className="shrink-0 text-xs text-[var(--ink-4)] w-20">{label}</dt>
          <dd
            className={cn(
              "min-w-0 flex-1 truncate text-right text-sm",
              value ? "text-[var(--ink)]" : "text-[var(--ink-4)]",
            )}
          >
            {value || "—"}
          </dd>
        </div>
      ))}
    </dl>
  );
}
