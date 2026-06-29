type ReferenceStatus = string | null | undefined;

interface ReportJobReferences {
  theme: { id?: string; productId?: string | null } | null;
  product: { id?: string } | null;
  templateVersion: { status?: ReferenceStatus } | null;
  dataSource: { parseStatus?: ReferenceStatus } | null;
}

export function reportJobReferenceErrors(refs: ReportJobReferences) {
  const details: Array<{ path: string; message: string }> = [];
  if (!refs.theme) {
    details.push({ path: "theme_id", message: "主题不存在" });
  }
  if (!refs.product) {
    details.push({ path: "product_id", message: "品种不存在" });
  }
  if (!refs.templateVersion) {
    details.push({ path: "template_version_id", message: "模板版本不存在" });
  }
  if (!refs.dataSource) {
    details.push({ path: "data_source_id", message: "数据源不存在" });
  }
  if (refs.templateVersion && refs.templateVersion.status !== "published") {
    details.push({
      path: "template_version_id",
      message: "模板版本未发布，禁止创建生成任务",
    });
  }
  if (refs.dataSource && refs.dataSource.parseStatus === "failed") {
    details.push({
      path: "data_source_id",
      message: "数据源解析失败",
    });
  }
  if (
    refs.theme &&
    refs.product &&
    refs.theme.productId !== undefined &&
    refs.theme.productId !== null &&
    refs.theme.productId !== refs.product.id
  ) {
    details.push({
      path: "theme_id",
      message: "报告主题不属于所选品种",
    });
  }
  return details;
}
