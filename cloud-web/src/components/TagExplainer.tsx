import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { HelpCircle, X } from 'lucide-react';
import { getTagExplainer, type TagExplainerEntry } from '../lib/tagExplainers.ts';

interface PopoverState {
  entry: TagExplainerEntry;
  anchorRect: DOMRect;
}

interface TagExplainerContextValue {
  openTag: (tag: string, anchorEl: HTMLElement | null) => void;
  closeTag: () => void;
}

const TagExplainerContext = createContext<TagExplainerContextValue | null>(null);

const SEMANTIC_TAG_SELECTOR = [
  '.tag-strong-buy',
  '.tag-buy',
  '.tag-hold',
  '.tag-sell',
  '.tag-strong-sell',
  '.tag-action-buy-now',
  '.tag-action-accumulate',
  '.tag-action-wait',
  '.tag-action-avoid',
  '.tag-action-momentum',
  '.tag-safe',
  '.tag-mod',
  '.tag-risk-high',
  '.tag-stage-1',
  '.tag-stage-2',
  '.tag-stage-3',
  '.tag-stage-4',
  '.tag-conf-h',
  '.tag-conf-m',
  '.tag-conf-l',
  '.tag-prestige',
  '.tag-verified-ai',
  '.tag-verified-manual',
  '.tag-derived',
  '.tag-playbook',
  '.tag-tech-bull',
  '.tag-tech-bear',
  '.tag-neutral',
].join(', ');

function computePopoverStyle(rect: DOMRect): React.CSSProperties {
  const width = Math.min(300, Math.max(240, window.innerWidth - 24));
  const estHeight = 200;
  const headerGuard = 60;
  const bottomGuard = 16;

  let top = rect.bottom + 8;
  if (top + estHeight > window.innerHeight - bottomGuard && rect.top - estHeight - 8 > headerGuard) {
    top = Math.max(headerGuard, rect.top - estHeight - 8);
  } else if (top < headerGuard) {
    top = headerGuard;
  }

  let left = rect.left;
  if (left + width > window.innerWidth - 12) {
    left = window.innerWidth - width - 12;
  }
  if (left < 12) left = 12;

  return {
    position: 'fixed',
    top: Math.round(top),
    left: Math.round(left),
    width: Math.round(width),
    zIndex: 70,
  };
}

export function TagExplainerProvider({
  children,
  methodologyHref = '/methodology',
  onOpenMethodology,
}: {
  children: React.ReactNode;
  methodologyHref?: string;
  onOpenMethodology?: () => void;
}) {
  const [state, setState] = useState<PopoverState | null>(null);
  const popoverRef = useRef<HTMLDivElement>(null);

  const openTag = useCallback((tag: string, anchorEl: HTMLElement | null) => {
    if (!anchorEl) return;
    const entry = getTagExplainer(tag);
    setState({ entry, anchorRect: anchorEl.getBoundingClientRect() });
  }, []);

  const closeTag = useCallback(() => setState(null), []);

  // Delegated CAPTURE-phase click handler so tag clicks ALWAYS intercept before React row-expand/navigate handlers
  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (popoverRef.current?.contains(target)) return;

      const explicitEl = target.closest<HTMLElement>('[data-tag-explain]');
      if (explicitEl) {
        const tag = explicitEl.getAttribute('data-tag-explain') || explicitEl.textContent || '';
        if (tag.trim()) {
          e.preventDefault();
          e.stopPropagation();
          openTag(tag, explicitEl);
        }
        return;
      }

      const tagEl = target.closest<HTMLElement>(SEMANTIC_TAG_SELECTOR);
      if (tagEl && tagEl.tagName !== 'BUTTON' && !tagEl.closest('button, a, select')) {
        const text = (tagEl.getAttribute('data-tag-label') || tagEl.textContent || '').trim();
        if (text && text.length <= 42) {
          e.preventDefault();
          e.stopPropagation();
          openTag(text, tagEl);
        }
      }
    };

    const handlePointerDown = (e: PointerEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (popoverRef.current?.contains(target)) return;
      const explicitEl = target.closest<HTMLElement>('[data-tag-explain]');
      if (explicitEl) {
        e.stopPropagation();
        return;
      }
      const tagEl = target.closest<HTMLElement>(SEMANTIC_TAG_SELECTOR);
      if (tagEl && tagEl.tagName !== 'BUTTON' && !tagEl.closest('button, a, select')) {
        e.stopPropagation();
      }
    };

    document.addEventListener('pointerdown', handlePointerDown, true);
    document.addEventListener('click', handleClick, true);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown, true);
      document.removeEventListener('click', handleClick, true);
    };
  }, [openTag]);

  // Dismiss on outside click, Escape, resize, or external scroll (no backdrop blur)
  useEffect(() => {
    if (!state) return;
    const onMouseDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (popoverRef.current?.contains(target)) return;
      setState(null);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setState(null);
    };
    const onResize = () => setState(null);
    const onScroll = (e: Event) => {
      if (popoverRef.current && e.target instanceof Node && popoverRef.current.contains(e.target)) {
        return;
      }
      setState(null);
    };

    window.addEventListener('mousedown', onMouseDown);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', onResize);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      window.removeEventListener('mousedown', onMouseDown);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [state]);

  return (
    <TagExplainerContext.Provider value={{ openTag, closeTag }}>
      {children}
      {state &&
        createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label={`Explanation for ${state.entry.title}`}
            style={computePopoverStyle(state.anchorRect)}
            className="rounded-[var(--radius-tile)] border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-2xl p-3 space-y-2 max-h-[65vh] overflow-y-auto"
          >
            <div className="flex items-start justify-between gap-2">
              <span className={`inline-flex items-center px-2 py-0.5 text-[10px] uppercase tracking-wide ${state.entry.tierClass}`}>
                {state.entry.title}
              </span>
              <button
                type="button"
                onClick={closeTag}
                aria-label="Close explanation"
                className="p-0.5 rounded-[var(--radius-chip)] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-inset)] transition-colors"
              >
                <X size={13} />
              </button>
            </div>

            <div className="space-y-1.5 text-[11px] leading-relaxed">
              <div>
                <div className="text-[9px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  What it means
                </div>
                <p className="text-[var(--text-primary)]">{state.entry.meaning}</p>
              </div>
              <div>
                <div className="text-[9px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  How to read it
                </div>
                <p className="text-[var(--text-secondary)]">{state.entry.howToRead}</p>
              </div>
              <div className="pt-1 border-t border-[var(--border-subtle)]">
                <span className="font-semibold text-amber-700 dark:text-amber-400">Watch out: </span>
                <span className="text-[var(--text-secondary)]">{state.entry.watchOut}</span>
              </div>
            </div>

            {onOpenMethodology ? (
              <button
                type="button"
                onClick={() => {
                  closeTag();
                  onOpenMethodology();
                }}
                className="text-[10px] font-medium text-[var(--accent-text)] hover:underline"
              >
                Learn more in Methodology →
              </button>
            ) : (
              <a
                href={methodologyHref}
                onClick={closeTag}
                className="inline-block text-[10px] font-medium text-[var(--accent-text)] hover:underline"
              >
                Learn more in Methodology →
              </a>
            )}
          </div>,
          document.body,
        )}
    </TagExplainerContext.Provider>
  );
}

export function useTagExplainer(): TagExplainerContextValue {
  const ctx = useContext(TagExplainerContext);
  if (!ctx) {
    return { openTag: () => undefined, closeTag: () => undefined };
  }
  return ctx;
}

export function TagInfoButton({
  tag,
  title,
  className = '',
}: {
  tag: string;
  title?: string;
  className?: string;
}) {
  return (
    <button
      type="button"
      data-tag-explain={tag}
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
      }}
      aria-label={`Explain ${tag}`}
      title={title || `What does ${tag} mean?`}
      className={`inline-flex items-center justify-center p-0.5 rounded-full text-[var(--text-muted)] hover:text-[var(--accent-text)] hover:bg-[var(--bg-inset)] transition-colors shrink-0 ${className}`}
    >
      <HelpCircle size={12} strokeWidth={1.8} />
    </button>
  );
}

export function TagExplainerTrigger({
  tag,
  children,
  className = '',
}: {
  tag: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      role="button"
      tabIndex={0}
      data-tag-explain={tag}
      onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          e.stopPropagation();
          e.currentTarget.click();
        }
      }}
      className={`cursor-pointer ${className}`}
    >
      {children}
    </span>
  );
}
