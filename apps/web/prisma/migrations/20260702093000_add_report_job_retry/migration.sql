-- AlterTable
ALTER TABLE "report_jobs" ADD COLUMN "retry_of_job_id" TEXT;
ALTER TABLE "report_jobs" ADD COLUMN "retry_request_id" TEXT;

-- CreateIndex
CREATE UNIQUE INDEX "report_jobs_retry_request_id_key" ON "report_jobs"("retry_request_id");
CREATE INDEX "report_jobs_retry_of_job_id_idx" ON "report_jobs"("retry_of_job_id");

-- AddForeignKey
ALTER TABLE "report_jobs" ADD CONSTRAINT "report_jobs_retry_of_job_id_fkey"
  FOREIGN KEY ("retry_of_job_id") REFERENCES "report_jobs"("id")
  ON DELETE SET NULL ON UPDATE CASCADE;
