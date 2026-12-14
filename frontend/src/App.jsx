import { useCallback, useEffect, useRef, useState } from "react";
import { streamChat } from "./api.js";

const SUGGESTIONS = [
  "Show me panjabi under 2000 taka",
  "Cheapest polo shirts",
  "Most expensive panjabi",
];

export default function App() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [selectedSlug, setSelectedSlug] = useState(null);
  const threadId = useRef(crypto.randomUUID());
  const abortRef = useRef(null);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const updateLast = (fn) =>
    setMessages((prev) => {
      const next = [...prev];
      next[next.length - 1] = fn(next[next.length - 1]);
      return next;
    });

  async function send(text) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setBusy(true);
    setMessages((prev) => [
      ...prev,
      { role: "user", text: message },
      { role: "assistant", text: "", products: [], searches: [], streaming: true },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat({
        message,
        threadId: threadId.current,
        signal: controller.signal,
        onMeta: ({ thread_id }) => (threadId.current = thread_id),
        onToolCall: (call) =>
          updateLast((m) => ({ ...m, text: "", searches: [...m.searches, call.args] })),
        onProducts: (products) =>
          updateLast((m) => ({ ...m, products: mergeById(m.products, products) })),
        onToken: (token) => updateLast((m) => ({ ...m, text: m.text + token })),
        onDone: (reply) => updateLast((m) => ({ ...m, text: reply || m.text, streaming: false })),
        onError: (error) => updateLast((m) => ({ ...m, error, streaming: false })),
      });
    } catch (err) {
      if (err.name !== "AbortError") {
        updateLast((m) => ({ ...m, error: err.message }));
      }
    } finally {
      updateLast((m) => ({ ...m, streaming: false }));
      abortRef.current = null;
      setBusy(false);
    }
  }

  function newChat() {
    abortRef.current?.abort();
    threadId.current = crypto.randomUUID();
    setMessages([]);
  }

  const openProduct = useCallback((slug) => setSelectedSlug(slug), []);
  const closeProduct = useCallback(() => setSelectedSlug(null), []);

  return (
    <div className="app">
      <header>
        <h1>Shopping Assistant</h1>
        <button className="ghost" onClick={newChat} disabled={!messages.length}>
          New chat
        </button>
      </header>

      <main>
        {!messages.length && (
          <div className="empty">
            <p>Ask about products, prices or availability.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="ghost" onClick={() => send(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m, i) => (
          <Message key={i} message={m} onProductClick={openProduct} />
        ))}
        <div ref={bottomRef} />
      </main>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about a product…"
          autoFocus
        />
        {busy ? (
          <button type="button" onClick={() => abortRef.current?.abort()}>
            Stop
          </button>
        ) : (
          <button type="submit" disabled={!input.trim()}>
            Send
          </button>
        )}
      </form>

      {selectedSlug && <ProductDetailModal slug={selectedSlug} onClose={closeProduct} />}
    </div>
  );
}

// ─── Message ────────────────────────────────────────────────────────────────

function Message({ message: m, onProductClick }) {
  if (m.role === "user") {
    return <div className="bubble user">{m.text}</div>;
  }
  return (
    <div className="assistant">
      {/* search chips */}
      {m.searches.map((s, i) => (
        <div key={i} className="search-chip">
          Searched "{s.query}"{describeFilters(s)}
        </div>
      ))}

      {/* error */}
      {m.error && <div className="error">Error: {m.error}</div>}

      {/* product cards */}
      {m.products.length > 0 && (
        <div className="products">
          {m.products.map((p) => (
            <ProductCard key={p.id} product={p} onClick={() => onProductClick(p.slug)} />
          ))}
        </div>
      )}

      {/* reply text — always last so it's visible after a long product grid */}
      {(m.text || m.streaming) && (
        <div className="bubble bot">
          {m.text}
          {m.streaming && <span className="cursor" />}
        </div>
      )}
    </div>
  );
}

// ─── Product card (clickable) ────────────────────────────────────────────────

function ProductCard({ product: p, onClick }) {
  const inStock = p.has_website_stock || p.has_store_stock;
  return (
    <button className="card" onClick={onClick} title="View details">
      {p.image_urls?.[0] && (
        <img src={p.image_urls[0]} alt={p.title} loading="lazy" />
      )}
      <div className="card-body">
        <div className="title">{p.title}</div>
        <div className="code">{p.code}</div>
        <div className="price">
          {p.currency} {p.sell_price?.toLocaleString()}
          {p.discount_amount > 0 && (
            <span className="discount">−{p.discount_amount}</span>
          )}
        </div>
        <div className={inStock ? "stock in" : "stock out"}>{stockLabel(p)}</div>
      </div>
    </button>
  );
}

// ─── Product detail modal ────────────────────────────────────────────────────

function ProductDetailModal({ slug, onClose }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [imgIdx, setImgIdx] = useState(0);

  useEffect(() => {
    setLoading(true);
    setError(null);
    setData(null);
    setImgIdx(0);
    fetch(`/products/${slug}`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((body) => setData(body.data))
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [slug]);

  // close on Escape
  useEffect(() => {
    const handler = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  // collect all images from attach_details
  const images = data
    ? (data.attach_details ?? []).flatMap((ad) =>
        (ad.prod_attach ?? []).map((pa) => pa.attachment?.image_url).filter(Boolean)
      )
    : [];

  const price = data?.sell_price;
  const discount = data?.discount_amount || 0;
  const finalPrice = data?.min_price_after_discount ?? price;
  const vatAmt = data?.min_price_vat_amount ?? 0;
  const inStock = data?.has_website_stock || data?.has_store_stock;

  return (
    <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true">
        <button className="modal-close ghost" onClick={onClose} aria-label="Close">✕</button>

        {loading && <div className="modal-loading">Loading…</div>}
        {error && <div className="modal-error">Could not load product: {error}</div>}

        {data && (
          <div className="modal-body">
            {/* Image gallery */}
            <div className="gallery">
              <div className="gallery-main">
                {images[imgIdx] && (
                  <img src={images[imgIdx]} alt={data.title} />
                )}
              </div>
              {images.length > 1 && (
                <div className="gallery-thumbs">
                  {images.map((url, i) => (
                    <button
                      key={i}
                      className={`thumb ${i === imgIdx ? "active" : ""}`}
                      onClick={() => setImgIdx(i)}
                    >
                      <img src={url} alt="" />
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Info */}
            <div className="modal-info">
              {data.brand && <div className="brand">{data.brand.title}</div>}
              <h2>{data.title}</h2>
              <div className="detail-code">Code: {data.product_code}</div>
              {data.productStyleColor && (
                <div className="detail-color">Color: {data.productStyleColor.title}</div>
              )}

              {/* Price block */}
              <div className="detail-price-block">
                <span className="detail-price">
                  {data.currency} {finalPrice?.toLocaleString()}
                </span>
                {discount > 0 && (
                  <span className="detail-original">
                    {data.currency} {price?.toLocaleString()}
                  </span>
                )}
                {vatAmt > 0 && (
                  <span className="detail-vat">+{data.currency} {vatAmt} VAT</span>
                )}
              </div>

              <div className={`detail-stock ${inStock ? "in" : "out"}`}>
                {stockLabel(data)}
              </div>

              {/* Description */}
              {data.description && (
                <div
                  className="detail-desc"
                  dangerouslySetInnerHTML={{ __html: data.description }}
                />
              )}

              {/* Details list */}
              {data.details && (
                <div
                  className="detail-desc"
                  dangerouslySetInnerHTML={{ __html: data.details }}
                />
              )}

              {/* Specifications */}
              {data.productSpecifications?.map((spec) => (
                <div key={spec.id} className="detail-spec">
                  <div className="spec-title">{spec.specifications?.title}</div>
                  <div
                    className="spec-body"
                    dangerouslySetInnerHTML={{ __html: spec.details }}
                  />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function stockLabel(p) {
  if (p.has_website_stock && p.has_store_stock) return "Online & in store";
  if (p.has_website_stock) return "Online only";
  if (p.has_store_stock) return "In store only";
  return "Out of stock";
}

function describeFilters(s) {
  const parts = [];
  if (s.min_price != null) parts.push(`from ${s.min_price}`);
  if (s.max_price != null) parts.push(`up to ${s.max_price}`);
  if (s.sort === "price_low_to_high") parts.push("cheapest first");
  if (s.sort === "price_high_to_low") parts.push("priciest first");
  if (s.page > 1) parts.push(`page ${s.page}`);
  return parts.length ? ` · ${parts.join(", ")}` : "";
}

function mergeById(existing, incoming) {
  const seen = new Set(existing.map((p) => p.id));
  return [...existing, ...incoming.filter((p) => !seen.has(p.id))];
}
