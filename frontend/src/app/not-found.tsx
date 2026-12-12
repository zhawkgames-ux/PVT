import Link from "next/link";

import { buttonClass } from "@/components/ui/button";
import { StatusMessage } from "@/components/ui/status-message";

export default function NotFound() {
  return (
    <StatusMessage
      code="404"
      title="Page not found"
      actions={
        <Link href="/" className={buttonClass}>
          Back to dashboard
        </Link>
      }
    >
      This page doesn&apos;t exist. Use the search above to find a company by ticker or name.
    </StatusMessage>
  );
}
