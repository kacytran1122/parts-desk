import type { ReactNode } from "react";

/** The files that a page needs. Only the build knows them all, see scripts/build.mjs. */
export interface Files {
  script: string;
  preloads: string[];
  styles: string[];
}

interface FrameProps {
  title: string;
  description?: string;
  files: Files;
  children: ReactNode;
}

const at = (file: string) => `/static/${file}`;

/** Everything around a page, down to the first line that a browser reads. So the project needs no HTML files. */
export function Frame({ title, description, files, children }: FrameProps) {
  return (
    <html lang="en">
      <head>
        <meta charSet="utf-8" />
        <meta name="viewport" content="width=device-width, initial-scale=1" />
        <title>{title}</title>
        {description && <meta name="description" content={description} />}
        <link rel="icon" href={at("favicon.svg")} type="image/svg+xml" />
        <link rel="preload" href={at("fonts/nunito-700.woff2")} as="font" type="font/woff2" crossOrigin="anonymous" />
        <script src={at("theme.js")} />
        <script type="module" src={at(files.script)} />
        {files.preloads.map((file) => <link key={file} rel="modulepreload" href={at(file)} />)}
        {files.styles.map((file) => <link key={file} rel="stylesheet" href={at(file)} />)}
      </head>
      <body><div id="root">{children}</div></body>
    </html>
  );
}
