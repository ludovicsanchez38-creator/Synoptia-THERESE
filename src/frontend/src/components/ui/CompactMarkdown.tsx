import { Children, isValidElement } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

import { cn } from '../../lib/utils';
import { ImageNonAffichee } from './ImageNonAffichee';

const components: Components = {
  p: ({ children }) => <p className="mb-2 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="mb-2 list-disc space-y-1 pl-5 last:mb-0">{children}</ul>,
  ol: ({ children }) => <ol className="mb-2 list-decimal space-y-1 pl-5 last:mb-0">{children}</ol>,
  li: ({ children }) => <li>{children}</li>,
  h1: ({ children }) => <h3 className="mb-2 mt-3 text-sm font-bold first:mt-0">{children}</h3>,
  h2: ({ children }) => <h3 className="mb-2 mt-3 text-sm font-bold first:mt-0">{children}</h3>,
  h3: ({ children }) => <h3 className="mb-2 mt-3 text-sm font-bold first:mt-0">{children}</h3>,
  strong: ({ children }) => <strong className="font-semibold text-text">{children}</strong>,
  em: ({ children }) => <em className="italic">{children}</em>,
  table: ({ children }) => (
    <div className="my-2 max-w-full overflow-x-auto">
      <table className="w-full border-collapse text-left">{children}</table>
    </div>
  ),
  th: ({ children, style }) => (
    <th scope="col" style={style} className="border border-border bg-surface-2 px-2 py-1 font-semibold">{children}</th>
  ),
  td: ({ children, style }) => (
    <td style={style} className="border border-border px-2 py-1 align-top">{children}</td>
  ),
  blockquote: ({ children }) => (
    <blockquote className="my-2 border-l-2 border-border pl-3 text-text-muted">
      {children}
    </blockquote>
  ),
  pre: ({ children }) => (
    <pre className="my-2 max-w-full overflow-x-auto rounded-sm bg-surface-2 p-3">{Children.map(children, (enfant) => isValidElement<{ children?: React.ReactNode }>(enfant) ? <code className="block font-mono text-[0.92em] text-text">{enfant.props.children}</code> : enfant)}</pre>
  ),
  code: ({ children }) => (
    <code className="rounded-sm bg-surface-2 px-1 py-0.5 font-mono text-[0.92em] text-text">
      {children}
    </code>
  ),
  a: ({ href, children }) => {
    if (!href) return <span>{children}</span>;
    // B-435 : tout lien qui sort de la page (absolu ou relatif) s'ouvre isolé.
    const external = !href.startsWith('#');
    return (
      <a
        href={href}
        {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
        className="text-accent underline decoration-current/40 underline-offset-2"
      >
        {children}
      </a>
    );
  },
  img: ({ alt }) => <ImageNonAffichee alt={alt} />,
};

// Sur une carte d’accord, le libellé seul peut masquer la destination.
// Le lien reste du texte, même pour les chemins relatifs du projet.
const apercu: Components = {
  ...components,
  a: ({ href, children }) => (
    <span>
      <span>{children}</span>
      {/* « ada@exemple.test (mailto:ada@exemple.test) » : une adresse qui se dit déjà ne se répète pas. */}
      {href && href !== children && href !== `mailto:${String(children)}` && <> (<bdi className="[overflow-wrap:anywhere]">{href}</bdi>)</>}
    </span>
  ),
};

function safeUrl(url: string): string {
  return /^(?:https?:|mailto:|tel:|\/|#)/i.test(url) ? url : '';
}

export function CompactMarkdown({
  children,
  className,
  liensActifs = true,
}: {
  children: string;
  className?: string;
  liensActifs?: boolean;
}) {
  return (
    <div className={cn('break-words', className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={liensActifs ? components : apercu}
        urlTransform={liensActifs ? safeUrl : (url, cle, noeud) => (
          noeud.tagName === 'a' && cle === 'href' ? url : ''
        )}
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
