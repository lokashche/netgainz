"use client";

// What the signed-in person may do, so a screen does not offer what the server would
// refuse. The server checks every action itself; hiding a button protects nothing.

import { createContext, useContext } from "react";
import type { Role, StaffRole } from "./types";

const RoleContext = createContext<{ role: Role; loginsOffered: StaffRole[] }>({ role: "owner", loginsOffered: [] });

export function RoleProvider({
  role,
  loginsOffered,
  children,
}: {
  role: Role;
  loginsOffered: StaffRole[];
  children: React.ReactNode;
}) {
  return <RoleContext.Provider value={{ role, loginsOffered }}>{children}</RoleContext.Provider>;
}

export function useRole() {
  const { role, loginsOffered } = useContext(RoleContext);
  return {
    /** The roles this kind of business gives its staff, as the server lists them. */
    loginsOffered,
    owner: role === "owner",
    /** Bills customers and takes their money. */
    sells: role === "owner" || role === "desk" || role === "sales",
    /** Enters what suppliers send. Paying them is the owner's. */
    buys: role === "owner" || role === "purchases",
    /** Sees the accounts and the GST. */
    books: role === "owner" || role === "accountant",
  };
}
