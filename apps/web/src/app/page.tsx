"use client";

import { useState, useEffect, useRef } from "react";
import Link from "next/link";
import { motion, useInView } from "motion/react";
import {
  FileText,
  CheckCircle,
  Zap,
  Download,
  ChevronRight,
  Upload,
  Shield,
  ArrowRight,
  Star,
  LayoutTemplate,
  ScanLine,
  FileCheck,
  AlertCircle,
  Clock,
  Menu,
  X,
} from "lucide-react";

/* ─────────────────────────────────────────────
   Animated gradient orb background
───────────────────────────────────────────── */
function Background() {
  return (
    <div className="fixed inset-0 -z-10 overflow-hidden pointer-events-none">
      <div className="absolute inset-0 bg-[#f8f9ff]" />
      <div
        className="absolute inset-0 opacity-[0.035]"
        style={{
          backgroundImage:
            "linear-gradient(#2563eb 1px, transparent 1px), linear-gradient(90deg, #2563eb 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />
      <div
        className="absolute -top-40 right-0 w-[900px] h-[900px] rounded-full opacity-[0.13]"
        style={{
          background:
            "radial-gradient(circle, #7c3aed 0%, #2563eb 50%, transparent 70%)",
          filter: "blur(80px)",
        }}
      />
      <div
        className="absolute top-[40%] -left-40 w-[600px] h-[600px] rounded-full opacity-[0.08]"
        style={{
          background: "radial-gradient(circle, #2563eb 0%, transparent 70%)",
          filter: "blur(60px)",
        }}
      />
      {[...Array(24)].map((_, i) => (
        <div
          key={i}
          className="absolute rounded-full"
          style={{
            width: i % 3 === 0 ? "3px" : "2px",
            height: i % 3 === 0 ? "3px" : "2px",
            background:
              i % 2 === 0
                ? "rgba(37,99,235,0.35)"
                : "rgba(124,58,237,0.25)",
            left: `${(i * 13 + 7) % 100}%`,
            top: `${(i * 17 + 11) % 100}%`,
            animation: `particleFloat ${4 + (i % 5)}s ease-in-out infinite alternate`,
            animationDelay: `${i * 0.3}s`,
          }}
        />
      ))}
      <style>{`
        @keyframes particleFloat {
          0% { transform: translateY(0) translateX(0); opacity: 0.3; }
          100% { transform: translateY(-18px) translateX(8px); opacity: 0.7; }
        }
      `}</style>
    </div>
  );
}

/* ─────────────────────────────────────────────
   Navbar
───────────────────────────────────────────── */
function Navbar() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 20);
    window.addEventListener("scroll", onScroll);
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const navItems = [
    { label: "核心能力", href: "#features" },
    { label: "使用流程", href: "#workflow" },
    { label: "质量保障", href: "#quality" },
    { label: "交付结果", href: "#delivery" },
  ];

  return (
    <header
      className="fixed top-0 inset-x-0 z-50 transition-all duration-300"
      style={{
        background: scrolled
          ? "rgba(248,249,255,0.82)"
          : "rgba(248,249,255,0.5)",
        backdropFilter: "blur(20px)",
        WebkitBackdropFilter: "blur(20px)",
        borderBottom: scrolled
          ? "1px solid rgba(37,99,235,0.10)"
          : "1px solid transparent",
        boxShadow: scrolled ? "0 2px 24px rgba(37,99,235,0.06)" : "none",
      }}
    >
      <div className="max-w-[1200px] mx-auto px-6 h-16 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-2.5">
          <div
            className="w-8 h-8 rounded-lg flex items-center justify-center text-white text-sm font-bold"
            style={{
              background: "linear-gradient(135deg, #2563eb, #7c3aed)",
              boxShadow: "0 4px 12px rgba(37,99,235,0.35)",
            }}
          >
            报
          </div>
          <span className="font-semibold text-[#0d0f1a] text-[15px] tracking-tight">
            报告大师
          </span>
        </Link>

        <nav className="hidden md:flex items-center gap-8" aria-label="主导航">
          {navItems.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="text-[13.5px] text-[#4b5563] hover:text-[#2563eb] transition-colors font-medium"
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="hidden md:flex items-center gap-3">
          <Link
            href="/reports"
            className="text-[13.5px] text-[#4b5563] hover:text-[#2563eb] transition-colors font-medium px-4 py-2 rounded-lg hover:bg-blue-50"
          >
            查看记录
          </Link>
          <Link
            href="/reports/new"
            className="inline-flex items-center gap-1 text-[13.5px] text-white font-medium px-5 py-2 rounded-lg transition-all hover:shadow-lg hover:scale-[1.02]"
            style={{
              background: "linear-gradient(135deg, #2563eb, #7c3aed)",
              boxShadow: "0 2px 12px rgba(37,99,235,0.3)",
            }}
          >
            进入工作台
            <ArrowRight size={14} aria-hidden />
          </Link>
        </div>

        <button
          className="md:hidden p-2 rounded-lg text-[#4b5563]"
          onClick={() => setOpen(!open)}
          aria-label={open ? "关闭菜单" : "打开菜单"}
        >
          {open ? <X size={20} /> : <Menu size={20} />}
        </button>
      </div>

      {open && (
        <div className="md:hidden px-6 pb-4 flex flex-col gap-3">
          {navItems.map((item) => (
            <a
              key={item.href}
              href={item.href}
              onClick={() => setOpen(false)}
              className="text-[14px] text-[#4b5563] py-2 border-b border-blue-50"
            >
              {item.label}
            </a>
          ))}
          <div className="flex gap-3 pt-2">
            <Link
              href="/reports"
              className="flex-1 text-center text-[13px] text-[#4b5563] border border-gray-200 rounded-lg py-2"
            >
              查看记录
            </Link>
            <Link
              href="/reports/new"
              className="flex-1 text-center text-[13px] text-white rounded-lg py-2 font-medium"
              style={{ background: "linear-gradient(135deg, #2563eb, #7c3aed)" }}
            >
              进入工作台
            </Link>
          </div>
        </div>
      )}
    </header>
  );
}

/* ─────────────────────────────────────────────
   Hero workflow visual
───────────────────────────────────────────── */
function HeroVisual() {
  return (
    <div className="relative w-full h-[520px] flex items-center justify-center select-none">
      <div
        className="absolute inset-0 rounded-3xl opacity-20"
        style={{
          background:
            "radial-gradient(ellipse 70% 60% at 50% 50%, #7c3aed, transparent)",
          filter: "blur(30px)",
        }}
      />

      <div className="relative z-10 flex flex-col items-center">
        <AIEngineOrb />

        {[
          { label: "正在解析问卷", color: "#2563eb", top: "-80px", left: "-20px", delay: 0 },
          { label: "撰写报告大纲", color: "#7c3aed", top: "-60px", right: "-20px", delay: 0.4 },
          { label: "匹配 Word 模板", color: "#0891b2", bottom: "-70px", left: "-30px", delay: 0.8 },
          { label: "通过质量检查", color: "#10b981", bottom: "-60px", right: "-10px", delay: 1.2 },
          { label: "Word 报告已生成", color: "#f59e0b", top: "40px", right: "-130px", delay: 1.6 },
        ].map((chip, i) => (
          <motion.div
            key={i}
            className="absolute flex items-center gap-1.5 px-3 py-1.5 rounded-full text-white text-[11px] font-medium"
            style={{
              background: `${chip.color}dd`,
              boxShadow: `0 4px 14px ${chip.color}55`,
              backdropFilter: "blur(8px)",
              top: chip.top,
              bottom: chip.bottom,
              left: chip.left,
              right: chip.right,
              border: `1px solid ${chip.color}88`,
            }}
            animate={{ y: [0, -6, 0] }}
            transition={{
              duration: 3,
              repeat: Infinity,
              delay: chip.delay,
              ease: "easeInOut",
            }}
          >
            <span
              className="w-1.5 h-1.5 rounded-full animate-pulse"
              style={{ background: "white" }}
            />
            {chip.label}
          </motion.div>
        ))}
      </div>

      <motion.div
        className="absolute left-0 top-1/2 -translate-y-1/2"
        animate={{ y: [0, -8, 0] }}
        transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
      >
        <FileCard
          title="问卷文件"
          subtitle="客户满意度问卷.xlsx"
          icon="Excel"
          lines={["回收问卷：1,247 份", "题目：32 道", "覆盖维度：5 个模块"]}
          color="#2563eb"
        />
      </motion.div>

      <motion.div
        className="absolute right-0 top-1/2 -translate-y-1/2"
        animate={{ y: [0, 8, 0] }}
        transition={{ duration: 4, repeat: Infinity, ease: "easeInOut", delay: 1 }}
      >
        <FileCard
          title="最终报告"
          subtitle="Q3 客户满意度报告.docx"
          icon="Word"
          lines={["章节：8 个", "段落：24 段", "质量检查：已通过 ✓"]}
          color="#7c3aed"
        />
      </motion.div>

      <svg
        className="absolute inset-0 w-full h-full pointer-events-none"
        style={{ overflow: "visible" }}
      >
        <defs>
          <linearGradient id="lineL" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#2563eb" stopOpacity="0" />
            <stop offset="50%" stopColor="#2563eb" stopOpacity="0.8" />
            <stop offset="100%" stopColor="#7c3aed" stopOpacity="0.6" />
          </linearGradient>
          <linearGradient id="lineR" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#7c3aed" stopOpacity="0.6" />
            <stop offset="50%" stopColor="#7c3aed" stopOpacity="0.8" />
            <stop offset="100%" stopColor="#7c3aed" stopOpacity="0" />
          </linearGradient>
          <filter id="glow">
            <feGaussianBlur stdDeviation="3" result="coloredBlur" />
            <feMerge>
              <feMergeNode in="coloredBlur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <path
          d="M 165 260 Q 240 230 320 260"
          stroke="url(#lineL)"
          strokeWidth="2"
          fill="none"
          filter="url(#glow)"
          strokeDasharray="6 3"
        >
          <animate
            attributeName="stroke-dashoffset"
            from="100"
            to="0"
            dur="2s"
            repeatCount="indefinite"
          />
        </path>
        <path
          d="M 380 260 Q 460 230 540 260"
          stroke="url(#lineR)"
          strokeWidth="2"
          fill="none"
          filter="url(#glow)"
          strokeDasharray="6 3"
        >
          <animate
            attributeName="stroke-dashoffset"
            from="100"
            to="0"
            dur="2s"
            repeatCount="indefinite"
          />
        </path>
      </svg>
    </div>
  );
}

function AIEngineOrb() {
  return (
    <motion.div
      className="relative w-[120px] h-[120px] flex items-center justify-center"
      animate={{ rotate: 360 }}
      transition={{ duration: 24, repeat: Infinity, ease: "linear" }}
      style={{ transformOrigin: "center" }}
    >
      <div
        className="absolute inset-0 rounded-full border-2 opacity-40"
        style={{ borderColor: "#2563eb", borderStyle: "dashed" }}
      />
      <div
        className="absolute inset-4 rounded-full border opacity-60"
        style={{
          borderColor: "#7c3aed",
          boxShadow: "0 0 24px rgba(124,58,237,0.4)",
        }}
      />
      <motion.div
        className="relative w-[68px] h-[68px] rounded-full flex items-center justify-center text-white"
        style={{
          background: "linear-gradient(135deg, #2563eb, #7c3aed)",
          boxShadow:
            "0 0 40px rgba(124,58,237,0.6), 0 0 80px rgba(37,99,235,0.3), inset 0 1px 0 rgba(255,255,255,0.3)",
        }}
        animate={{ rotate: -360 }}
        transition={{ duration: 24, repeat: Infinity, ease: "linear" }}
      >
        <Zap size={28} className="opacity-90" />
      </motion.div>
      {[0, 90, 180, 270].map((deg) => (
        <div
          key={deg}
          className="absolute w-2 h-2 rounded-full"
          style={{
            background: deg % 180 === 0 ? "#2563eb" : "#7c3aed",
            boxShadow: `0 0 8px ${deg % 180 === 0 ? "#2563eb" : "#7c3aed"}`,
            transform: `rotate(${deg}deg) translateX(54px)`,
          }}
        />
      ))}
    </motion.div>
  );
}

function FileCard({
  title,
  subtitle,
  icon,
  lines,
  color,
}: {
  title: string;
  subtitle: string;
  icon: string;
  lines: string[];
  color: string;
}) {
  return (
    <div
      className="w-[168px] rounded-2xl p-4"
      style={{
        background: "rgba(255,255,255,0.88)",
        backdropFilter: "blur(16px)",
        border: `1px solid ${color}28`,
        boxShadow: `0 8px 40px rgba(0,0,0,0.10), 0 0 0 1px ${color}15`,
      }}
    >
      <div
        className="w-10 h-10 rounded-xl flex items-center justify-center mb-3 text-white text-[10px] font-bold"
        style={{
          background: `linear-gradient(135deg, ${color}cc, ${color})`,
          boxShadow: `0 4px 12px ${color}44`,
        }}
      >
        {icon}
      </div>
      <div className="text-[12px] font-semibold text-[#0d0f1a] mb-0.5">
        {title}
      </div>
      <div className="text-[10px] text-[#6b7280] mb-3 truncate">{subtitle}</div>
      <div className="space-y-1.5">
        {lines.map((line, i) => (
          <div
            key={i}
            className="text-[10px] text-[#6b7280] flex items-center gap-1.5"
          >
            <div
              className="w-1 h-1 rounded-full flex-shrink-0"
              style={{ background: color }}
            />
            {line}
          </div>
        ))}
      </div>
    </div>
  );
}

/* ─────────────────────────────────────────────
   Reveal section
───────────────────────────────────────────── */
function RevealSection({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: "-80px" });
  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y: 32 }}
      animate={inView ? { opacity: 1, y: 0 } : {}}
      transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

function SectionLabel({ text }: { text: string }) {
  return (
    <div
      className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-[12px] font-semibold mb-5"
      style={{
        background:
          "linear-gradient(135deg, rgba(37,99,235,0.08), rgba(124,58,237,0.08))",
        border: "1px solid rgba(37,99,235,0.18)",
        color: "#2563eb",
      }}
    >
      <span className="w-1.5 h-1.5 rounded-full bg-[#2563eb] animate-pulse" />
      {text}
    </div>
  );
}

/* ─────────────────────────────────────────────
   Workflow Section
───────────────────────────────────────────── */
const workflowSteps = [
  {
    num: "01",
    title: "上传问卷",
    icon: Upload,
    input: "Excel 或 Word 问卷",
    output: "可识别的问卷内容",
    status: "自动识别",
    color: "#2563eb",
    desc: "支持上传 Excel 和 Word 格式的问卷文件，系统自动识别题目、选项和样本数量。",
  },
  {
    num: "02",
    title: "选择重点问题",
    icon: Star,
    input: "全部问题列表",
    output: "重点分析的问题",
    status: "人工确认",
    color: "#7c3aed",
    desc: "从识别结果中选择需要在报告里重点分析的问题，支持批量勾选和优先级排序。",
  },
  {
    num: "03",
    title: "撰写报告内容",
    icon: Zap,
    input: "重点问题 + 问卷数据",
    output: "完整报告大纲",
    status: "AI 撰写",
    color: "#0891b2",
    desc: "AI 自动撰写章节、分析段落和数据解读，形成一份完整的报告大纲。",
  },
  {
    num: "04",
    title: "套入模板交付",
    icon: LayoutTemplate,
    input: "报告大纲 + Word 模板",
    output: "可下载的 Word 报告",
    status: "自动完成",
    color: "#10b981",
    desc: "把撰写好的内容自动套入预设的 Word 模板，经过质量检查后生成最终可交付的报告。",
  },
];

function WorkflowSection() {
  return (
    <section id="workflow" className="py-24 px-6">
      <div className="max-w-[1200px] mx-auto">
        <RevealSection className="text-center mb-16">
          <SectionLabel text="使用流程" />
          <h2 className="text-3xl md:text-4xl font-bold text-[#0d0f1a] mb-4 leading-tight">
            四步走，每一步都看得见、查得到
          </h2>
          <p className="text-[#6b7280] text-[16px] max-w-xl mx-auto">
            从上传文件到拿到报告，每一步都有清晰记录，全程公开透明。
          </p>
        </RevealSection>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-5">
          {workflowSteps.map((step, i) => (
            <RevealSection key={i}>
              <motion.div
                className="relative rounded-2xl p-6 h-full group cursor-default"
                style={{
                  background: "rgba(255,255,255,0.80)",
                  border: "1px solid rgba(37,99,235,0.10)",
                  backdropFilter: "blur(12px)",
                  boxShadow: "0 4px 24px rgba(0,0,0,0.06)",
                }}
                whileHover={{
                  y: -6,
                  boxShadow: `0 12px 40px rgba(0,0,0,0.10), 0 0 0 1px ${step.color}30`,
                }}
                transition={{ duration: 0.25 }}
              >
                <div
                  className="text-[11px] font-bold tracking-wide mb-4"
                  style={{ color: step.color, opacity: 0.75 }}
                >
                  第 {i + 1} 步
                </div>

                <div
                  className="w-12 h-12 rounded-xl flex items-center justify-center mb-4 text-white"
                  style={{
                    background: `linear-gradient(135deg, ${step.color}cc, ${step.color})`,
                    boxShadow: `0 4px 16px ${step.color}44`,
                  }}
                >
                  <step.icon size={22} />
                </div>

                <h3 className="text-[16px] font-semibold text-[#0d0f1a] mb-2">
                  {step.title}
                </h3>
                <p className="text-[13px] text-[#6b7280] mb-4 leading-relaxed">
                  {step.desc}
                </p>

                <div className="space-y-2 mt-auto">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-medium px-2 py-0.5 rounded-md bg-gray-100 text-[#6b7280]">
                      输入
                    </span>
                    <span className="text-[11px] text-[#374151]">{step.input}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className="text-[10px] font-medium px-2 py-0.5 rounded-md text-white"
                      style={{ background: step.color }}
                    >
                      输出
                    </span>
                    <span className="text-[11px] text-[#374151]">{step.output}</span>
                  </div>
                </div>

                <div
                  className="absolute top-4 right-4 text-[10px] font-medium px-2.5 py-1 rounded-full"
                  style={{
                    background: `${step.color}14`,
                    color: step.color,
                    border: `1px solid ${step.color}30`,
                  }}
                >
                  {step.status}
                </div>

                {i < 3 && (
                  <div
                    className="hidden lg:flex absolute -right-3 top-1/2 -translate-y-1/2 z-10 w-6 h-6 rounded-full items-center justify-center"
                    style={{
                      background: "white",
                      border: `2px solid ${step.color}40`,
                      boxShadow: `0 0 12px ${step.color}30`,
                    }}
                  >
                    <ChevronRight size={12} style={{ color: step.color }} />
                  </div>
                )}
              </motion.div>
            </RevealSection>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ─────────────────────────────────────────────
   Capabilities
───────────────────────────────────────────── */
function ParseVisual() {
  return (
    <div
      className="relative rounded-xl overflow-hidden"
      style={{
        background:
          "linear-gradient(135deg, rgba(37,99,235,0.06), rgba(37,99,235,0.02))",
        border: "1px solid rgba(37,99,235,0.12)",
        padding: "16px",
      }}
    >
      {[
        "Q1. 您对产品满意度？ ★★★★☆",
        "Q2. 推荐意愿评分：8.4 分",
        "Q3. 最希望改进的功能",
        "回收问卷：1,247 份  有效率：96.2%",
      ].map((line, i) => (
        <div key={i} className="flex items-center gap-2 mb-2 last:mb-0">
          <div className="w-1.5 h-1.5 rounded-full bg-[#2563eb] opacity-60 flex-shrink-0" />
          <div className="text-[11px] text-[#374151]">{line}</div>
        </div>
      ))}
      <div className="mt-3 pt-3 border-t border-blue-100 flex items-center gap-1.5">
        <CheckCircle size={12} className="text-[#10b981]" />
        <span className="text-[10px] text-[#10b981] font-medium">
          已识别 · 共 32 道题
        </span>
      </div>
    </div>
  );
}

function JsonVisual() {
  return (
    <div
      className="relative rounded-xl overflow-hidden"
      style={{
        background:
          "linear-gradient(135deg, rgba(124,58,237,0.08), rgba(124,58,237,0.02))",
        border: "1px solid rgba(124,58,237,0.18)",
        padding: "16px",
      }}
    >
      <div className="text-[11px] text-[#0d0f1a] font-semibold mb-2">
        报告大纲预览
      </div>
      {[
        { tag: "一", text: "整体满意度分析" },
        { tag: "二", text: "核心功能评价" },
        { tag: "三", text: "改进建议与优先级" },
      ].map((s, i) => (
        <div key={i} className="flex items-start gap-2 mb-2">
          <span
            className="text-[9px] font-bold text-white rounded w-4 h-4 flex items-center justify-center flex-shrink-0 mt-0.5"
            style={{ background: "#7c3aed" }}
          >
            {s.tag}
          </span>
          <div className="text-[11px] text-[#374151] leading-relaxed">
            {s.text}
            <div className="text-[10px] text-[#9ca3af] mt-0.5">
              {i === 0
                ? "受访者整体满意度评分约 4.2…"
                : i === 1
                  ? "数据展示与图表功能得分最高…"
                  : "建议优先优化导出体验…"}
            </div>
          </div>
        </div>
      ))}
      <div className="mt-3 pt-3 border-t border-purple-100 flex items-center gap-1.5">
        <span className="w-1.5 h-1.5 rounded-full bg-[#7c3aed] animate-pulse" />
        <span className="text-[10px] text-[#7c3aed] font-medium">
          AI 正在撰写报告内容...
        </span>
      </div>
    </div>
  );
}

function DocxVisual() {
  return (
    <div
      className="relative rounded-xl overflow-hidden"
      style={{
        background: "rgba(255,255,255,0.9)",
        border: "1px solid rgba(16,185,129,0.18)",
        padding: "14px",
        boxShadow: "0 4px 16px rgba(16,185,129,0.08)",
      }}
    >
      <div className="flex items-center gap-2 mb-3">
        <div className="w-6 h-6 rounded bg-[#10b981] flex items-center justify-center text-white text-[9px] font-bold">
          W
        </div>
        <span className="text-[11px] font-semibold text-[#0d0f1a]">
          Q3 客户满意度报告.docx
        </span>
      </div>
      {[
        "封面 · 目录 · 内容摘要",
        "第一章：整体满意度",
        "第二章：功能评价分析",
        "附录：数据明细表",
      ].map((line, i) => (
        <div key={i} className="flex items-center gap-2 mb-1.5 last:mb-0">
          <FileText size={10} className="text-[#10b981]" />
          <div className="text-[10px] text-[#374151]">{line}</div>
        </div>
      ))}
      <div className="mt-3 pt-3 border-t border-green-50 flex items-center justify-between">
        <span className="text-[10px] text-[#10b981] font-medium flex items-center gap-1">
          <CheckCircle size={10} /> 已通过检查
        </span>
        <span
          className="text-[10px] text-white font-medium px-2.5 py-1 rounded-lg"
          style={{ background: "#10b981" }}
        >
          下载报告
        </span>
      </div>
    </div>
  );
}

const capabilities = [
  {
    icon: ScanLine,
    title: "智能识别",
    subtitle: "自动认出问卷内容，零配置上手",
    color: "#2563eb",
    points: [
      "自动认出 Excel / Word 问卷文件",
      "自动提取题目、选项、编号、样本数量",
      "多维度数据分组与汇总分析",
      "支持人群对比与交叉分析",
    ],
    Visual: ParseVisual,
  },
  {
    icon: Zap,
    title: "AI 撰写",
    subtitle: "自动写出可继续修改的报告大纲",
    color: "#7c3aed",
    points: [
      "自动撰写章节与段落",
      "按主题组织报告结构",
      "自动给出数据解读与重点结论",
      "支持反复重写和手动调整",
    ],
    Visual: JsonVisual,
  },
  {
    icon: LayoutTemplate,
    title: "一键交付",
    subtitle: "套入模板生成可下载的 Word 报告",
    color: "#10b981",
    points: [
      "自动套入预设的 Word 模板",
      "段落、图表、样式完整保留",
      "生成可直接打开的 Word 文件",
      "支持多套模板切换与自定义",
    ],
    Visual: DocxVisual,
  },
];

function CapabilitiesSection() {
  return (
    <section
      id="features"
      className="py-24 px-6"
      style={{
        background:
          "linear-gradient(180deg, transparent, rgba(37,99,235,0.03) 50%, transparent)",
      }}
    >
      <div className="max-w-[1200px] mx-auto">
        <RevealSection className="text-center mb-16">
          <SectionLabel text="核心能力" />
          <h2 className="text-3xl md:text-4xl font-bold text-[#0d0f1a] mb-4 leading-tight">
            三大能力，保证报告稳定交付
          </h2>
          <p className="text-[#6b7280] text-[16px] max-w-xl mx-auto">
            从读懂问卷到写出内容、再到一键交付 Word，每一步都有 AI 帮你完成。
          </p>
        </RevealSection>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {capabilities.map((cap, i) => (
            <RevealSection key={i}>
              <motion.div
                className="rounded-2xl p-7 h-full flex flex-col group"
                style={{
                  background: "rgba(255,255,255,0.85)",
                  border: "1px solid rgba(37,99,235,0.10)",
                  backdropFilter: "blur(12px)",
                  boxShadow: "0 4px 24px rgba(0,0,0,0.05)",
                }}
                whileHover={{
                  y: -6,
                  boxShadow: `0 16px 48px rgba(0,0,0,0.10), 0 0 0 1px ${cap.color}25`,
                }}
                transition={{ duration: 0.25 }}
              >
                <div className="flex items-start justify-between mb-5">
                  <div
                    className="w-12 h-12 rounded-xl flex items-center justify-center text-white"
                    style={{
                      background: `linear-gradient(135deg, ${cap.color}cc, ${cap.color})`,
                      boxShadow: `0 4px 16px ${cap.color}44`,
                    }}
                  >
                    <cap.icon size={22} />
                  </div>
                </div>

                <h3 className="text-[18px] font-bold text-[#0d0f1a] mb-1">
                  {cap.title}
                </h3>
                <p className="text-[13px] text-[#6b7280] mb-5">
                  {cap.subtitle}
                </p>

                <div className="mb-5">
                  <cap.Visual />
                </div>

                <ul className="space-y-2.5 mt-auto">
                  {cap.points.map((pt, j) => (
                    <li
                      key={j}
                      className="flex items-start gap-2.5 text-[13px] text-[#374151]"
                    >
                      <div
                        className="w-4 h-4 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5"
                        style={{
                          background: `${cap.color}18`,
                          border: `1px solid ${cap.color}40`,
                        }}
                      >
                        <div
                          className="w-1.5 h-1.5 rounded-full"
                          style={{ background: cap.color }}
                        />
                      </div>
                      {pt}
                    </li>
                  ))}
                </ul>
              </motion.div>
            </RevealSection>
          ))}
        </div>
      </div>
    </section>
  );
}

/* ─────────────────────────────────────────────
   Quality Assurance
───────────────────────────────────────────── */
const qcItems = [
  { label: "文件格式检查", desc: "确认 Excel / Word 文件能正常打开", status: "pass" },
  { label: "模板段落检查", desc: "确认模板里每个位置都已填好", status: "pass" },
  { label: "内容完整性检查", desc: "确认必填内容没有遗漏", status: "pass" },
  { label: "撰写过程检查", desc: "AI 撰写过程未出现异常", status: "pass" },
  { label: "人工复核提示", desc: "标出需要人工再确认的段落", status: "warn" },
  { label: "出错不发报告", desc: "任意环节出问题都会中止输出", status: "info" },
];

function QualitySection() {
  const ref = useRef(null);
  const inView = useInView(ref, { once: true, margin: "-80px" });

  return (
    <section id="quality" className="py-24 px-6">
      <div className="max-w-[1200px] mx-auto">
        <RevealSection className="text-center mb-16">
          <SectionLabel text="质量保障" />
          <h2 className="text-3xl md:text-4xl font-bold text-[#0d0f1a] mb-4 leading-tight">
            每一份报告，发出前都会过一遍质量检查
          </h2>
          <p className="text-[#6b7280] text-[16px] max-w-xl mx-auto">
            六项检查任意一项不通过，都会中止报告生成，避免半成品流出。
          </p>
        </RevealSection>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-center">
          <RevealSection>
            <div className="relative flex items-center justify-center py-8">
              <motion.div
                className="relative"
                animate={{ y: [0, -8, 0] }}
                transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
              >
                <div
                  className="absolute -bottom-2 left-4 right-4 h-full rounded-2xl"
                  style={{
                    background: "rgba(37,99,235,0.08)",
                    transform: "rotate(2deg)",
                  }}
                />
                <div
                  className="absolute -bottom-1 left-2 right-2 h-full rounded-2xl"
                  style={{
                    background: "rgba(37,99,235,0.05)",
                    transform: "rotate(1deg)",
                  }}
                />
                <div
                  className="relative w-[320px] rounded-2xl p-6"
                  style={{
                    background: "rgba(255,255,255,0.95)",
                    border: "1px solid rgba(37,99,235,0.14)",
                    boxShadow:
                      "0 20px 60px rgba(37,99,235,0.12), 0 4px 16px rgba(0,0,0,0.06)",
                  }}
                >
                  <div
                    className="flex items-center gap-3 mb-4 pb-4"
                    style={{ borderBottom: "1px solid rgba(37,99,235,0.08)" }}
                  >
                    <div
                      className="w-10 h-10 rounded-xl flex items-center justify-center text-white font-bold text-sm"
                      style={{
                        background:
                          "linear-gradient(135deg, #2563eb, #7c3aed)",
                      }}
                    >
                      W
                    </div>
                    <div>
                      <div className="text-[13px] font-semibold text-[#0d0f1a]">
                        客户满意度调研报告 Q3
                      </div>
                      <div className="text-[11px] text-[#6b7280]">
                        Q3 客户满意度报告.docx
                      </div>
                    </div>
                    <span
                      className="ml-auto text-[10px] font-medium px-2.5 py-1 rounded-full"
                      style={{
                        background: "rgba(16,185,129,0.1)",
                        color: "#10b981",
                        border: "1px solid rgba(16,185,129,0.25)",
                      }}
                    >
                      ✓ 已通过检查
                    </span>
                  </div>
                  {[
                    "内容摘要",
                    "整体满意度概览",
                    "核心功能评价",
                    "改进建议与优先级",
                    "附录：原始数据",
                  ].map((ch, i) => (
                    <div
                      key={i}
                      className="flex items-center gap-3 py-2.5 border-b border-gray-50 last:border-0"
                    >
                      <div
                        className="w-5 h-5 rounded flex items-center justify-center text-[9px] font-bold text-white"
                        style={{
                          background:
                            i === 0
                              ? "#2563eb"
                              : i === 4
                                ? "#6b7280"
                                : "#7c3aed",
                        }}
                      >
                        {i + 1}
                      </div>
                      <span className="text-[12px] text-[#374151]">{ch}</span>
                      <ChevronRight
                        size={12}
                        className="ml-auto text-[#9ca3af]"
                      />
                    </div>
                  ))}
                  <div className="mt-4 flex gap-2">
                    <Link
                      href="/reports"
                      className="flex-1 flex items-center justify-center gap-1.5 text-[12px] text-white font-medium py-2.5 rounded-xl"
                      style={{
                        background:
                          "linear-gradient(135deg, #2563eb, #7c3aed)",
                      }}
                    >
                      <Download size={13} /> 下载报告
                    </Link>
                    <Link
                      href="/reports"
                      className="flex items-center justify-center gap-1.5 text-[12px] text-[#6b7280] border border-gray-200 font-medium px-4 py-2.5 rounded-xl hover:border-blue-300 hover:text-blue-600 transition-colors"
                    >
                      预览
                    </Link>
                  </div>
                </div>
              </motion.div>
            </div>
          </RevealSection>

          <RevealSection>
            <div
              className="rounded-2xl p-6"
              style={{
                background: "rgba(255,255,255,0.85)",
                border: "1px solid rgba(37,99,235,0.10)",
                backdropFilter: "blur(12px)",
                boxShadow: "0 4px 24px rgba(0,0,0,0.05)",
              }}
            >
              <div className="flex items-center justify-between mb-6">
                <div className="flex items-center gap-2">
                  <Shield size={18} className="text-[#2563eb]" />
                  <span className="text-[15px] font-semibold text-[#0d0f1a]">
                    检查结果
                  </span>
                </div>
                <span
                  className="text-[11px] font-medium px-3 py-1 rounded-full"
                  style={{
                    background: "rgba(16,185,129,0.1)",
                    color: "#10b981",
                    border: "1px solid rgba(16,185,129,0.25)",
                  }}
                >
                  全部通过
                </span>
              </div>

              <div ref={ref} className="space-y-3">
                {qcItems.map((item, i) => (
                  <motion.div
                    key={i}
                    className="flex items-start gap-3 p-3.5 rounded-xl"
                    style={{
                      background:
                        item.status === "pass"
                          ? "rgba(16,185,129,0.04)"
                          : item.status === "warn"
                            ? "rgba(245,158,11,0.04)"
                            : "rgba(37,99,235,0.04)",
                      border:
                        item.status === "pass"
                          ? "1px solid rgba(16,185,129,0.12)"
                          : item.status === "warn"
                            ? "1px solid rgba(245,158,11,0.15)"
                            : "1px solid rgba(37,99,235,0.12)",
                    }}
                    initial={{ opacity: 0, x: 16 }}
                    animate={inView ? { opacity: 1, x: 0 } : {}}
                    transition={{ duration: 0.4, delay: i * 0.12 }}
                  >
                    <div className="mt-0.5">
                      {item.status === "pass" ? (
                        <CheckCircle size={15} className="text-[#10b981]" />
                      ) : item.status === "warn" ? (
                        <AlertCircle size={15} className="text-[#f59e0b]" />
                      ) : (
                        <Shield size={15} className="text-[#2563eb]" />
                      )}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-[13px] font-medium text-[#0d0f1a]">
                        {item.label}
                      </div>
                      <div className="text-[11px] text-[#6b7280] mt-0.5">
                        {item.desc}
                      </div>
                    </div>
                    <span
                      className="text-[10px] font-medium px-2 py-0.5 rounded-md flex-shrink-0"
                      style={{
                        background:
                          item.status === "pass"
                            ? "rgba(16,185,129,0.15)"
                            : item.status === "warn"
                              ? "rgba(245,158,11,0.15)"
                              : "rgba(37,99,235,0.12)",
                        color:
                          item.status === "pass"
                            ? "#10b981"
                            : item.status === "warn"
                              ? "#d97706"
                              : "#2563eb",
                      }}
                    >
                      {item.status === "pass"
                        ? "通过"
                        : item.status === "warn"
                          ? "提醒"
                          : "规则"}
                    </span>
                  </motion.div>
                ))}
              </div>

              <div
                className="mt-5 p-3.5 rounded-xl flex items-center gap-3"
                style={{
                  background:
                    "linear-gradient(135deg, rgba(37,99,235,0.06), rgba(124,58,237,0.06))",
                  border: "1px solid rgba(37,99,235,0.12)",
                }}
              >
                <Clock size={14} className="text-[#2563eb]" />
                <span className="text-[12px] text-[#374151]">
                  本次检查用时{" "}
                  <strong className="text-[#2563eb]">1.2 秒</strong>，报告已准备就绪
                </span>
              </div>
            </div>
          </RevealSection>
        </div>
      </div>
    </section>
  );
}

/* ─────────────────────────────────────────────
   Delivery Preview Section
───────────────────────────────────────────── */
function DeliverySection() {
  const items = [
    {
      icon: FileCheck,
      label: "可直接提交",
      desc: "章节完整、格式统一的标准 Word 文档，可直接发给客户或上级。",
      color: "#2563eb",
    },
    {
      icon: Download,
      label: "随时下载",
      desc: "生成后一键下载 Word 文件，并可查看所有历史报告记录。",
      color: "#7c3aed",
    },
    {
      icon: Shield,
      label: "过程可查",
      desc: "完整保留检查记录与撰写过程，便于复核和事后追溯。",
      color: "#10b981",
    },
  ];

  return (
    <section
      id="delivery"
      className="py-24 px-6"
      style={{
        background:
          "linear-gradient(180deg, transparent, rgba(124,58,237,0.03) 50%, transparent)",
      }}
    >
      <div className="max-w-[1200px] mx-auto">
        <RevealSection className="text-center mb-16">
          <SectionLabel text="交付结果" />
          <h2 className="text-3xl md:text-4xl font-bold text-[#0d0f1a] mb-4 leading-tight">
            最终交付的，是一份可直接使用的 Word 报告
          </h2>
          <p className="text-[#6b7280] text-[16px] max-w-xl mx-auto">
            可提交、可下载、可复核。报告由 AI 撰写、系统检查、人工确认，直接进入业务流转。
          </p>
        </RevealSection>

        <RevealSection>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {items.map((item, i) => (
              <motion.div
                key={i}
                className="rounded-2xl p-7 text-center group"
                style={{
                  background: "rgba(255,255,255,0.85)",
                  border: "1px solid rgba(37,99,235,0.10)",
                  backdropFilter: "blur(12px)",
                  boxShadow: "0 4px 24px rgba(0,0,0,0.05)",
                }}
                whileHover={{
                  y: -6,
                  boxShadow: `0 16px 48px rgba(0,0,0,0.10), 0 0 0 1px ${item.color}25`,
                }}
                transition={{ duration: 0.25 }}
              >
                <div
                  className="w-14 h-14 rounded-2xl flex items-center justify-center text-white mx-auto mb-4"
                  style={{
                    background: `linear-gradient(135deg, ${item.color}cc, ${item.color})`,
                    boxShadow: `0 6px 20px ${item.color}40`,
                  }}
                >
                  <item.icon size={26} />
                </div>
                <div className="text-[18px] font-bold text-[#0d0f1a] mb-2">
                  {item.label}
                </div>
                <p className="text-[13.5px] text-[#6b7280] leading-relaxed">
                  {item.desc}
                </p>
              </motion.div>
            ))}
          </div>
        </RevealSection>
      </div>
    </section>
  );
}

/* ─────────────────────────────────────────────
   CTA Section
───────────────────────────────────────────── */
function CTASection() {
  const docs = [
    { w: 56, h: 70, top: "15%", left: "6%", rotate: "-15deg", opacity: 0.18 },
    { w: 44, h: 56, top: "55%", left: "3%", rotate: "10deg", opacity: 0.12 },
    { w: 64, h: 80, top: "10%", right: "5%", rotate: "18deg", opacity: 0.18 },
    { w: 48, h: 60, top: "60%", right: "3%", rotate: "-8deg", opacity: 0.12 },
  ];

  return (
    <section className="py-24 px-6">
      <div className="max-w-[1200px] mx-auto">
        <RevealSection>
          <div
            className="relative rounded-3xl p-12 md:p-16 overflow-hidden text-center"
            style={{
              background:
                "linear-gradient(135deg, #1e3a8a, #2563eb 40%, #7c3aed 80%, #6d28d9)",
              boxShadow:
                "0 20px 80px rgba(37,99,235,0.35), 0 0 0 1px rgba(255,255,255,0.12)",
            }}
          >
            <div
              className="absolute inset-0 opacity-[0.06]"
              style={{
                backgroundImage:
                  "radial-gradient(circle, white 1px, transparent 1px)",
                backgroundSize: "32px 32px",
              }}
            />

            {docs.map((doc, i) => (
              <motion.div
                key={i}
                className="absolute rounded-lg border border-white"
                style={{
                  width: doc.w,
                  height: doc.h,
                  top: doc.top,
                  left: doc.left,
                  right: doc.right,
                  transform: `rotate(${doc.rotate})`,
                  background: "rgba(255,255,255,0.08)",
                  opacity: doc.opacity,
                }}
                animate={{ y: [0, -10, 0] }}
                transition={{
                  duration: 4 + i,
                  repeat: Infinity,
                  ease: "easeInOut",
                  delay: i * 0.7,
                }}
              />
            ))}

            <div className="relative z-10">
              <div
                className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full text-[12px] font-semibold mb-6 text-white"
                style={{
                  background: "rgba(255,255,255,0.15)",
                  border: "1px solid rgba(255,255,255,0.25)",
                }}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-white animate-pulse" />
                开始使用报告大师
              </div>

              <h2 className="text-3xl md:text-4xl font-bold text-white mb-4 leading-tight">
                上传一份问卷，生成第一份可交付报告
              </h2>
              <p className="text-blue-100 text-[16px] mb-10 max-w-lg mx-auto leading-relaxed">
                让 AI 帮你完成识别、撰写、检查和 Word 报告交付。全程可追溯，交付更可靠。
              </p>

              <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
                <motion.div
                  whileHover={{ scale: 1.03 }}
                  transition={{ duration: 0.2 }}
                >
                  <Link
                    href="/reports/new"
                    className="inline-flex items-center gap-2 px-8 py-4 rounded-xl text-[15px] font-semibold text-[#1e3a8a] bg-white"
                    style={{ boxShadow: "0 4px 24px rgba(0,0,0,0.15)" }}
                  >
                    <Upload size={18} />
                    开始生成报告
                  </Link>
                </motion.div>
                <Link
                  href="/reports"
                  className="inline-flex items-center gap-2 px-7 py-4 rounded-xl text-[15px] font-semibold text-white border border-white/30 hover:border-white/50 hover:bg-white/10 transition-all"
                >
                  查看报告记录
                  <ArrowRight size={16} />
                </Link>
              </div>

              <div className="mt-8 flex flex-wrap items-center justify-center gap-6 text-[12px] text-blue-200">
                <span className="flex items-center gap-1.5">
                  <CheckCircle size={12} /> 支持 Excel / Word 问卷
                </span>
                <span className="flex items-center gap-1.5">
                  <CheckCircle size={12} /> 无需任何代码基础
                </span>
                <span className="flex items-center gap-1.5">
                  <CheckCircle size={12} /> 10 分钟内拿到报告
                </span>
              </div>
            </div>
          </div>
        </RevealSection>
      </div>
    </section>
  );
}

/* ─────────────────────────────────────────────
   Builder Signature (彩蛋式开发者签名)
───────────────────────────────────────────── */
function BuilderSignature() {
  const [open, setOpen] = useState(false);
  const lines = [
    { k: "builder", v: "lee", c: "#60a5fa" },
    { k: "mission", v: "survey_to_report()", c: "#a78bfa" },
    { k: "output", v: "deliverable_docx", c: "#34d399" },
    { k: "status", v: "always_shipping", c: "#fbbf24" },
  ];

  return (
    <motion.div
      onHoverStart={() => setOpen(true)}
      onHoverEnd={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
      tabIndex={0}
      role="group"
      aria-label="Builder signature"
      animate={{ y: [0, -2, 0] }}
      transition={{ duration: 4.5, repeat: Infinity, ease: "easeInOut" }}
      className="relative group cursor-default select-none outline-none"
      style={{ width: open ? 320 : 220 }}
    >
      {/* 流光边框层 */}
      <div
        className="absolute -inset-px rounded-xl pointer-events-none"
        style={{
          background:
            "conic-gradient(from var(--bs-angle, 0deg), rgba(37,99,235,0) 0deg, rgba(37,99,235,0.55) 90deg, rgba(124,58,237,0.55) 180deg, rgba(37,99,235,0) 360deg)",
          filter: "blur(0.5px)",
          opacity: 0.85,
          animation: "builderSpin 6s linear infinite",
          WebkitMask:
            "linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)",
          WebkitMaskComposite: "xor",
          maskComposite: "exclude",
          padding: "1px",
        }}
      />

      {/* 卡片本体 */}
      <div
        className="relative rounded-xl overflow-hidden"
        style={{
          background:
            "linear-gradient(135deg, rgba(15,23,42,0.78), rgba(30,27,75,0.74))",
          backdropFilter: "blur(14px)",
          WebkitBackdropFilter: "blur(14px)",
          boxShadow:
            "0 8px 28px rgba(37,99,235,0.18), 0 0 0 1px rgba(255,255,255,0.04), inset 0 1px 0 rgba(255,255,255,0.06)",
        }}
      >
        {/* 顶部「终端窗口」装饰条 */}
        <div
          className="flex items-center gap-1.5 px-3 py-1.5"
          style={{
            borderBottom: "1px solid rgba(255,255,255,0.06)",
            background: "rgba(255,255,255,0.02)",
          }}
        >
          <span className="w-1.5 h-1.5 rounded-full bg-[#ef4444]/70" />
          <span className="w-1.5 h-1.5 rounded-full bg-[#f59e0b]/70" />
          <span className="w-1.5 h-1.5 rounded-full bg-[#10b981]/70" />
          <span className="ml-2 text-[9.5px] font-mono tracking-wider text-white/40">
            builder.sig
          </span>
          <span className="ml-auto flex items-center gap-1">
            <motion.span
              className="w-1.5 h-1.5 rounded-full bg-[#10b981]"
              animate={{ opacity: [0.35, 1, 0.35], scale: [1, 1.25, 1] }}
              transition={{ duration: 2.4, repeat: Infinity, ease: "easeInOut" }}
              style={{ boxShadow: "0 0 8px #10b981" }}
            />
            <span className="text-[9px] font-mono text-[#34d399]">
              online
            </span>
          </span>
        </div>

        {/* 默认态：Built by Lee */}
        <div className="px-3.5 py-2.5">
          <div className="flex items-center gap-2 font-mono">
            <span className="text-[#7c3aed] text-[11px]">$</span>
            <span className="text-[11.5px] text-white/90 font-semibold tracking-tight">
              Built by Lee
            </span>
            <motion.span
              className="inline-block w-[6px] h-[11px] bg-[#60a5fa] ml-0.5"
              animate={{ opacity: [1, 0, 1] }}
              transition={{ duration: 1.1, repeat: Infinity, ease: "linear" }}
            />
          </div>
          <div className="mt-1 text-[10.5px] text-white/55 leading-relaxed">
            一个人打磨的 AI 报告交付系统
          </div>
        </div>

        {/* 展开态：终端日志 + 说明 */}
        <motion.div
          initial={false}
          animate={{
            height: open ? "auto" : 0,
            opacity: open ? 1 : 0,
          }}
          transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}
          style={{ overflow: "hidden" }}
        >
          <div
            className="px-3.5 pb-3 pt-1 font-mono space-y-0.5"
            style={{ borderTop: "1px dashed rgba(255,255,255,0.08)" }}
          >
            {lines.map((l, i) => (
              <motion.div
                key={l.k}
                initial={{ opacity: 0, x: -4 }}
                animate={{ opacity: open ? 1 : 0, x: open ? 0 : -4 }}
                transition={{ delay: open ? i * 0.05 + 0.05 : 0, duration: 0.25 }}
                className="text-[10.5px] flex items-center gap-1.5"
              >
                <span className="text-white/30">{">"}</span>
                <span className="text-white/55">{l.k}:</span>
                <span style={{ color: l.c }}>{l.v}</span>
              </motion.div>
            ))}
          </div>
          <div className="px-3.5 pb-3 text-[10.5px] leading-relaxed text-white/60">
            把问卷解析、内容撰写、模板填充和质量检查串成完整闭环。不做半成品报告，只交付可检查、可追踪、可下载的
            Word 报告。
          </div>
        </motion.div>
      </div>

      <style>{`
        @property --bs-angle {
          syntax: '<angle>';
          inherits: false;
          initial-value: 0deg;
        }
        @keyframes builderSpin {
          to { --bs-angle: 360deg; }
        }
      `}</style>
    </motion.div>
  );
}

/* ─────────────────────────────────────────────
   Footer
───────────────────────────────────────────── */
function Footer() {
  return (
    <footer
      className="py-10 px-6"
      style={{ borderTop: "1px solid rgba(37,99,235,0.08)" }}
    >
      <div className="max-w-[1200px] mx-auto flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div
            className="w-7 h-7 rounded-lg flex items-center justify-center text-white text-[11px] font-bold"
            style={{ background: "linear-gradient(135deg, #2563eb, #7c3aed)" }}
          >
            报
          </div>
          <span className="font-semibold text-[#0d0f1a] text-[14px]">
            报告大师
          </span>
          <span className="text-[12px] text-[#9ca3af] ml-2">
            AI 报告生成工具
          </span>
        </div>
        <div className="flex items-center gap-6 text-[12px] text-[#6b7280]">
          {[
            { label: "核心能力", href: "#features" },
            { label: "使用流程", href: "#workflow" },
            { label: "质量保障", href: "#quality" },
            { label: "交付结果", href: "#delivery" },
          ].map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="hover:text-[#2563eb] transition-colors"
            >
              {item.label}
            </a>
          ))}
        </div>
        <BuilderSignature />
      </div>
    </footer>
  );
}

/* ─────────────────────────────────────────────
   Main Landing Page
───────────────────────────────────────────── */
export default function LandingPage() {
  return (
    <div
      className="min-h-screen font-sans"
      style={{
        fontFamily:
          "'Inter', 'PingFang SC', 'Microsoft YaHei', sans-serif",
      }}
    >
      <Background />
      <Navbar />

      {/* Hero Section */}
      <section className="pt-32 pb-20 px-6">
        <div className="max-w-[1200px] mx-auto">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-center">
            <motion.div
              initial={{ opacity: 0, y: 24 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
            >
              <div
                className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-[12px] font-semibold mb-6"
                style={{
                  background:
                    "linear-gradient(135deg, rgba(37,99,235,0.08), rgba(124,58,237,0.08))",
                  border: "1px solid rgba(37,99,235,0.18)",
                  color: "#2563eb",
                }}
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[#2563eb] animate-pulse" />
                AI 报告生成工具 · 全流程自动完成
              </div>

              <h1
                className="text-4xl md:text-5xl font-bold leading-[1.18] mb-5"
                style={{ color: "#0d0f1a", letterSpacing: "-0.02em" }}
              >
                从问卷到可交付报告，
                <br />
                <span
                  style={{
                    background: "linear-gradient(135deg, #2563eb, #7c3aed)",
                    WebkitBackgroundClip: "text",
                    WebkitTextFillColor: "transparent",
                    backgroundClip: "text",
                  }}
                >
                  让 AI 帮你撰写并检查
                </span>
              </h1>

              <p className="text-[16px] text-[#6b7280] leading-relaxed mb-8 max-w-[480px]">
                上传问卷文件，挑出重点问题，AI
                会自动写好报告内容并套入 Word 模板。整个过程可追溯、可复核、可直接交付。
              </p>

              <div className="flex flex-wrap gap-3 mb-8">
                <motion.div
                  whileHover={{ scale: 1.03 }}
                  transition={{ duration: 0.2 }}
                >
                  <Link
                    href="/reports/new"
                    className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl text-white text-[14px] font-semibold"
                    style={{
                      background:
                        "linear-gradient(135deg, #2563eb, #7c3aed)",
                      boxShadow: "0 4px 20px rgba(37,99,235,0.35)",
                    }}
                  >
                    <Upload size={16} />
                    开始生成报告
                  </Link>
                </motion.div>
                <Link
                  href="/reports"
                  className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl text-[#374151] text-[14px] font-medium border border-gray-200 hover:border-blue-300 hover:text-blue-600 transition-all bg-white/60 hover:bg-white"
                >
                  查看报告记录
                  <ArrowRight size={15} />
                </Link>
              </div>

              <div className="flex flex-wrap gap-2">
                {[
                  "支持 Excel / Word 问卷",
                  "AI 自动撰写报告内容",
                  "一键交付 Word 报告",
                ].map((tag, i) => (
                  <span
                    key={i}
                    className="inline-flex items-center gap-1.5 text-[11.5px] font-medium px-3 py-1.5 rounded-lg"
                    style={{
                      background: "rgba(255,255,255,0.8)",
                      border: "1px solid rgba(37,99,235,0.14)",
                      color: "#374151",
                    }}
                  >
                    <CheckCircle size={11} className="text-[#10b981]" />
                    {tag}
                  </span>
                ))}
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, scale: 0.92 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{
                duration: 0.8,
                delay: 0.15,
                ease: [0.22, 1, 0.36, 1],
              }}
            >
              <HeroVisual />
            </motion.div>
          </div>

          <motion.div
            className="mt-16 flex flex-wrap items-center justify-center gap-8"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, delay: 0.5 }}
          >
            {[
              { num: "10,000+", label: "份报告已生成" },
              { num: "98.6%", label: "检查通过率" },
              { num: "<10 分钟", label: "平均生成用时" },
              { num: "5 步", label: "完整使用流程" },
            ].map((stat, i) => (
              <div key={i} className="text-center">
                <div
                  className="text-2xl font-bold mb-0.5"
                  style={{
                    background: "linear-gradient(135deg, #2563eb, #7c3aed)",
                    WebkitBackgroundClip: "text",
                    WebkitTextFillColor: "transparent",
                    backgroundClip: "text",
                  }}
                >
                  {stat.num}
                </div>
                <div className="text-[12px] text-[#9ca3af]">{stat.label}</div>
              </div>
            ))}
          </motion.div>
        </div>
      </section>

      <WorkflowSection />
      <CapabilitiesSection />
      <QualitySection />
      <DeliverySection />
      <CTASection />
      <Footer />
    </div>
  );
}