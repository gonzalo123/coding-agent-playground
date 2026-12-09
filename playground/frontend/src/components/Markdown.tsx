import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

// Agent output is untrusted: no raw HTML, no images, only http/https/mailto links.
const SAFE_URL = /^(https?:|mailto:)/i;
const urlTransform = (url: string) => (SAFE_URL.test(url) ? url : "");

const components: Components = {
  h1: (p) => <h1 className="mt-3 mb-1 text-base font-semibold first:mt-0" {...strip(p)} />,
  h2: (p) => <h2 className="mt-3 mb-1 text-base font-semibold first:mt-0" {...strip(p)} />,
  h3: (p) => <h3 className="mt-3 mb-1 font-semibold first:mt-0" {...strip(p)} />,
  h4: (p) => <h4 className="mt-3 mb-1 font-semibold first:mt-0" {...strip(p)} />,
  h5: (p) => <h5 className="mt-3 mb-1 font-semibold first:mt-0" {...strip(p)} />,
  h6: (p) => <h6 className="mt-3 mb-1 font-semibold first:mt-0" {...strip(p)} />,
  p: (p) => <p className="my-2 first:mt-0 last:mb-0" {...strip(p)} />,
  ul: (p) => <ul className="my-2 list-disc pl-5 first:mt-0 last:mb-0" {...strip(p)} />,
  ol: (p) => <ol className="my-2 list-decimal pl-5 first:mt-0 last:mb-0" {...strip(p)} />,
  blockquote: (p) => (
    <blockquote className="my-2 border-l-2 border-zinc-300 pl-3 text-zinc-600 first:mt-0 last:mb-0" {...strip(p)} />
  ),
  pre: (p) => (
    <pre
      className="my-2 overflow-x-auto rounded bg-zinc-100 p-2 font-mono text-xs first:mt-0 last:mb-0 [&>code]:bg-transparent [&>code]:p-0"
      {...strip(p)}
    />
  ),
  code: (p) => <code className="rounded bg-zinc-100 px-1 font-mono text-[0.9em]" {...strip(p)} />,
  table: (p) => (
    <div className="my-2 overflow-x-auto first:mt-0 last:mb-0">
      <table className="border-collapse text-left" {...strip(p)} />
    </div>
  ),
  th: (p) => <th className="border border-zinc-300 px-2 py-1 font-semibold" {...strip(p)} />,
  td: (p) => <td className="border border-zinc-300 px-2 py-1" {...strip(p)} />,
  a: (p) => {
    const { href, ...rest } = strip(p);
    if (!href) return <span {...(rest as object)} />;
    return <a className="underline" target="_blank" rel="noopener noreferrer" title={href} {...rest} href={href} />;
  },
  img: ({ alt }) => <>{alt ?? ""}</>,
};

// Drop the hast `node` prop so it is not forwarded to the DOM.
function strip<T extends { node?: unknown }>(props: T): Omit<T, "node"> {
  const { node: _node, ...rest } = props;
  return rest;
}

export default function Markdown({ text }: { text: string }) {
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml urlTransform={urlTransform} components={components}>
      {text}
    </ReactMarkdown>
  );
}
