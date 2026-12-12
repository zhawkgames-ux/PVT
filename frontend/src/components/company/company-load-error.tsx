import { Notice } from "@/components/ui/notice";
import { RefreshButton } from "@/components/ui/refresh-button";

/** Shown instead of a company page when its data can't be loaded. */
export function CompanyLoadError({ ticker, message }: { ticker: string; message: string }) {
  return (
    <div className="p-4">
      <Notice tone="error">
        <p>
          Couldn&apos;t load {ticker.toUpperCase()}. {message}
        </p>
        <div className="mt-2">
          <RefreshButton />
        </div>
      </Notice>
    </div>
  );
}
