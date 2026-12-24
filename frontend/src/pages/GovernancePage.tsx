import React from "react";
import { useSearchParams } from "react-router-dom";
import { ShieldAlert, Building2, FileCheck2 } from "lucide-react";
import { useSessionStore } from "../store/session-store";
import { RiskRegisterView } from "../components/governance/RiskRegisterView";
import { VendorEvaluationView } from "../components/governance/VendorEvaluationView";
import { AuditChecklistView } from "../components/governance/AuditChecklistView";

export const GovernancePage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const { navigationState, setNavigationState } = useSessionStore();
  const savedTab =
    typeof navigationState?.governanceTab === "string" ? navigationState.governanceTab : "risk";
  const currentTab = searchParams.get("tab") || savedTab;

  const setTab = (tab: "risk" | "vendor" | "audit") => {
    setSearchParams({ tab });
    setNavigationState("governanceTab", tab);
  };

  return (
    <div className="space-y-6 page-enter">
      {/* Page Title & Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-border">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground">
            Governance & Compliance Hub
          </h1>
          <p className="text-xs sm:text-sm text-muted-foreground mt-1">
            Enterprise risk registers, multi-criteria vendor scorecards, and sequential audit policy verification.
          </p>
        </div>
      </div>

      {/* Accessible Tab Navigation Bar */}
      <div
        role="tablist"
        aria-label="Governance sections"
        className="flex flex-wrap items-center gap-2 border-b border-border pb-px"
      >
        <button
          type="button"
          role="tab"
          id="gov-tab-risk"
          aria-selected={currentTab === "risk"}
          aria-controls="gov-panel-risk"
          onClick={() => setTab("risk")}
          className={`flex items-center gap-2 px-4 py-2.5 text-xs font-medium rounded-t-lg transition-all border-b-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            currentTab === "risk"
              ? "border-primary text-primary bg-primary/10 font-semibold shadow-xs"
              : "border-transparent text-muted-foreground hover:text-foreground hover:bg-surface-hover"
          }`}
        >
          <ShieldAlert className="w-4 h-4 text-rose-500" aria-hidden="true" />
          <span>5×5 Risk Matrix & Register</span>
        </button>

        <button
          type="button"
          role="tab"
          id="gov-tab-vendor"
          aria-selected={currentTab === "vendor"}
          aria-controls="gov-panel-vendor"
          onClick={() => setTab("vendor")}
          className={`flex items-center gap-2 px-4 py-2.5 text-xs font-medium rounded-t-lg transition-all border-b-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            currentTab === "vendor"
              ? "border-primary text-primary bg-primary/10 font-semibold shadow-xs"
              : "border-transparent text-muted-foreground hover:text-foreground hover:bg-surface-hover"
          }`}
        >
          <Building2 className="w-4 h-4 text-amber-500" aria-hidden="true" />
          <span>Vendor Evaluations & Rankings</span>
        </button>

        <button
          type="button"
          role="tab"
          id="gov-tab-audit"
          aria-selected={currentTab === "audit"}
          aria-controls="gov-panel-audit"
          onClick={() => setTab("audit")}
          className={`flex items-center gap-2 px-4 py-2.5 text-xs font-medium rounded-t-lg transition-all border-b-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary ${
            currentTab === "audit"
              ? "border-primary text-primary bg-primary/10 font-semibold shadow-xs"
              : "border-transparent text-muted-foreground hover:text-foreground hover:bg-surface-hover"
          }`}
        >
          <FileCheck2 className="w-4 h-4 text-primary" aria-hidden="true" />
          <span>Sequential Audit Checklists</span>
        </button>
      </div>

      {/* Tab Panels */}
      <div>
        {currentTab === "risk" && (
          <div id="gov-panel-risk" role="tabpanel" aria-labelledby="gov-tab-risk">
            <RiskRegisterView />
          </div>
        )}
        {currentTab === "vendor" && (
          <div id="gov-panel-vendor" role="tabpanel" aria-labelledby="gov-tab-vendor">
            <VendorEvaluationView />
          </div>
        )}
        {currentTab === "audit" && (
          <div id="gov-panel-audit" role="tabpanel" aria-labelledby="gov-tab-audit">
            <AuditChecklistView />
          </div>
        )}
      </div>
    </div>
  );
};
