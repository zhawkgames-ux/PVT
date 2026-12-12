import Link from "next/link";

import { buttonClass } from "@/components/ui/button";
import { StatusMessage } from "@/components/ui/status-message";

export default function CompanyNotFound() {
  return (
    <StatusMessage
      code="404"
      title="Company not found"
      actions={
        <Link href="/" className={buttonClass}>
          Back to dashboard
        </Link>
      }
    >
      <p>
        No company in the directory has this ticker. Search by ticker or name instead (press /).
      </p>
      <p className="mt-2">
        Mock companies (DEMO1 to DEMO6) exist only while real SEC data is unavailable.
      </p>
    </StatusMessage>
  );
}
