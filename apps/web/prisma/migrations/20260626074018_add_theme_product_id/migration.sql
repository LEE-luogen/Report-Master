-- AlterTable
ALTER TABLE "report_themes" ADD COLUMN     "product_id" TEXT;

-- AddForeignKey
ALTER TABLE "report_themes" ADD CONSTRAINT "report_themes_product_id_fkey" FOREIGN KEY ("product_id") REFERENCES "products"("id") ON DELETE SET NULL ON UPDATE CASCADE;
