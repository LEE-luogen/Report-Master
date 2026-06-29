import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { reportJobReferenceErrors } from "./reference-validation";

function validRefs(parseStatus: "uploaded" | "parsing" | "parsed" | "failed") {
  return {
    theme: { id: "theme-1" },
    product: { id: "product-1" },
    templateVersion: { id: "template-version-1", status: "published" },
    dataSource: { id: "data-source-1", parseStatus },
  };
}

describe("reportJobReferenceErrors", () => {
  it("allows data sources that still need worker parsing", () => {
    for (const parseStatus of ["uploaded", "parsing", "parsed"] as const) {
      assert.deepEqual(reportJobReferenceErrors(validRefs(parseStatus)), []);
    }
  });

  it("rejects data sources that already failed parsing", () => {
    assert.deepEqual(reportJobReferenceErrors(validRefs("failed")), [
      { path: "data_source_id", message: "数据源解析失败" },
    ]);
  });

  it("rejects when theme.productId mismatches product.id", () => {
    const refs = {
      theme: { id: "theme-1", productId: "product-other" },
      product: { id: "product-1" },
      templateVersion: { id: "template-version-1", status: "published" },
      dataSource: { id: "data-source-1", parseStatus: "parsed" as const },
    };
    assert.deepEqual(reportJobReferenceErrors(refs), [
      { path: "theme_id", message: "报告主题不属于所选品种" },
    ]);
  });

  it("allows when theme.productId matches product.id", () => {
    const refs = {
      theme: { id: "theme-1", productId: "product-1" },
      product: { id: "product-1" },
      templateVersion: { id: "template-version-1", status: "published" },
      dataSource: { id: "data-source-1", parseStatus: "parsed" as const },
    };
    assert.deepEqual(reportJobReferenceErrors(refs), []);
  });
});
