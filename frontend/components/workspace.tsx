"use client";
// Workspace actions shared by the PDF viewer, chat cards and side panel:
// cards call goToPage/highlight to jump into the PDF and send() to run an agent command.
import { createContext, useContext } from "react";
import type { PilotState } from "@/lib/api";

export type PanelTab = "chat" | "sources" | "citations" | "visuals" | "summary" | "notes" | "podcast";

export type Workspace = {
  paperId: string | null;
  goToPage: (page: number) => void;
  highlight: (text: string, page?: number | null) => void;
  send: (text: string) => void;
  openTab: (tab: PanelTab) => void;
  updateState: (patch: Partial<PilotState>) => void;
  running: boolean;
};

const noop = () => {};

export const WorkspaceContext = createContext<Workspace>({
  paperId: null,
  goToPage: noop,
  highlight: noop,
  send: noop,
  openTab: noop,
  updateState: noop,
  running: false,
});

export const useWorkspace = () => useContext(WorkspaceContext);
