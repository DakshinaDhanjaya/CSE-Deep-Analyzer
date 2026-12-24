import { useEffect, useState, type RefObject } from 'react';
import { ArrowDown, ArrowUp } from 'lucide-react';

interface FloatingScrollButtonsProps {
  scrollContainerRef?: RefObject<HTMLElement | null>;
}

export default function FloatingScrollButtons({ scrollContainerRef }: FloatingScrollButtonsProps) {
  const [showUp, setShowUp] = useState(false);
  const [showDown, setShowDown] = useState(false);

  useEffect(() => {
    const getMetrics = () => {
      const el = scrollContainerRef?.current;
      if (el) {
        return {
          scrollTop: el.scrollTop,
          scrollHeight: el.scrollHeight,
          clientHeight: el.clientHeight,
        };
      }
      return {
        scrollTop: window.scrollY || document.documentElement.scrollTop || 0,
        scrollHeight: document.documentElement.scrollHeight,
        clientHeight: window.innerHeight,
      };
    };

    let rafId = 0;
    const update = () => {
      rafId = 0;
      const { scrollTop, scrollHeight, clientHeight } = getMetrics();
      const canScroll = scrollHeight > clientHeight + 80;
      const nextUp = canScroll && scrollTop > 300;
      const nextDown = canScroll && scrollTop + clientHeight < scrollHeight - 160;
      setShowUp((prev) => (prev === nextUp ? prev : nextUp));
      setShowDown((prev) => (prev === nextDown ? prev : nextDown));
    };
    const onScrollOrResize = () => {
      if (!rafId) rafId = window.requestAnimationFrame(update);
    };

    update();
    const target: EventTarget = scrollContainerRef?.current ?? window;
    target.addEventListener('scroll', onScrollOrResize, { passive: true });
    window.addEventListener('resize', onScrollOrResize, { passive: true });

    let ro: ResizeObserver | null = null;
    const observeTarget = scrollContainerRef?.current ?? document.body;
    if (observeTarget && typeof ResizeObserver !== 'undefined') {
      ro = new ResizeObserver(onScrollOrResize);
      ro.observe(observeTarget);
      if (observeTarget.firstElementChild) ro.observe(observeTarget.firstElementChild);
    }

    const interval = window.setInterval(update, 1500);
    return () => {
      target.removeEventListener('scroll', onScrollOrResize);
      window.removeEventListener('resize', onScrollOrResize);
      ro?.disconnect();
      window.clearInterval(interval);
      if (rafId) window.cancelAnimationFrame(rafId);
    };
  }, [scrollContainerRef]);

  if (!showUp && !showDown) return null;

  const scrollTo = (position: 'top' | 'bottom') => {
    const el = scrollContainerRef?.current;
    if (el) {
      el.scrollTo({
        top: position === 'top' ? 0 : el.scrollHeight,
        behavior: 'smooth',
      });
    } else {
      window.scrollTo({
        top: position === 'top' ? 0 : document.documentElement.scrollHeight,
        behavior: 'smooth',
      });
    }
  };

  const btnCls =
    'pointer-events-auto glass-fab w-9 h-9 flex items-center justify-center transition-colors duration-150';

  return (
    <div className="floating-scroll-wrap fixed bottom-20 md:bottom-5 right-4 md:right-5 z-30 flex flex-col gap-2 pointer-events-none">
      {showUp && (
        <button
          type="button"
          onClick={() => scrollTo('top')}
          aria-label="Scroll to top"
          title="Scroll to top"
          className={btnCls}
        >
          <ArrowUp size={15} />
        </button>
      )}
      {showDown && (
        <button
          type="button"
          onClick={() => scrollTo('bottom')}
          aria-label="Scroll to bottom"
          title="Scroll to bottom"
          className={btnCls}
        >
          <ArrowDown size={15} />
        </button>
      )}
    </div>
  );
}
