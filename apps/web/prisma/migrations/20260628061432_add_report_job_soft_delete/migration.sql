-- AlterTable
ALTER TABLE "report_jobs" ADD COLUMN     "deleted_at" TIMESTAMP(3),
ADD COLUMN     "deleted_by_id" TEXT;
