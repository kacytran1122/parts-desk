import type { ReactNode } from "react";
import { ThemeSwitch } from "./ThemeSwitch";

export function Brand() {
  return <a className="brand" href="/"><img src="/static/favicon.svg" alt="" width="42" height="42" /><span>Parts Desk</span></a>;
}

/** The bar at the top of every page. Its children stand between the name and the theme switch. */
export function Navbar({ children }: { children: ReactNode }) {
  return (
    <header className="navbar">
      <div className="wrap navbar-inner"><Brand />{children}<ThemeSwitch /></div>
    </header>
  );
}
