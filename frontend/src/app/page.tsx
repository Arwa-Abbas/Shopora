import Link from "next/link";

const Arrow = () => <span aria-hidden="true">→</span>;

function BrandMark() {
  return <span className="marketing-brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M6.7 8.1 12 5l5.3 3.1v7.8L12 19l-5.3-3.1Z"/><path d="m6.9 8.3 5.1 3 5.1-3M12 11.3V19"/></svg></span>;
}

export default function HomePage() {
  return <div className="marketing-page" id="top">
    <header className="marketing-nav">
      <Link className="marketing-brand" href="#top" aria-label="Shopora home"><BrandMark /><span><strong>Shopora</strong><small>AGENTIC SHOPPING</small></span></Link>
      <nav aria-label="Landing page navigation"><a href="#agent">The agent</a><a href="#workspace">Workspace</a><a href="#how">How it works</a><a href="#trust">Trust</a></nav>
      <div className="marketing-nav-actions"><Link className="marketing-signin" href="/login">Sign in</Link><Link className="marketing-primary compact" href="/login">Open workspace <Arrow /></Link></div>
    </header>

    <main>
      <section className="marketing-hero">
        <div className="hero-copy">
          <span className="marketing-kicker"><i /> Your catalog. Your constraints. One agent.</span>
          <p className="hero-pretitle">Shopping, reimagined around you.</p>
          <h1>Ask for what fits.<br />See <em>why</em> it was chosen.</h1>
          <p className="hero-lead">Shopora understands the request, applies your budget and rating limits, searches a grounded fashion catalog, and shows every step behind the answer.</p>
          <div className="hero-actions"><Link className="marketing-primary" href="/login">Try the shopping agent <Arrow /></Link><a className="marketing-secondary" href="#agent">Explore the workflow</a></div>
          <div className="hero-proof"><span><b>01</b> Constraint-aware</span><span><b>02</b> Catalog-grounded</span><span><b>03</b> Traceable answers</span></div>
        </div>

        <div className="workspace-preview" aria-label="Example Shopora agent workspace">
          <div className="preview-topbar"><span className="preview-dots"><i/><i/><i/></span><span>SHOPORA · GUEST WORKSPACE</span><strong><i/> CONNECTED</strong></div>
          <div className="preview-stages"><span className="active">01 · ASK</span><span>02 · ROUTE</span><span>03 · SEARCH</span><span>04 · ANSWER</span></div>
          <div className="preview-question"><small>YOUR REQUEST</small><p>Find breathable running shoes under $60 with good reviews.</p></div>
          <div className="preview-route"><span>Router</span><b>search</b><span>Budget</span><b>≤ $60</b><span>Rating</span><b>≥ 4.0</b></div>
          <div className="preview-result-head"><div><small>GROUNDED RESULTS</small><strong>3 matches worth a closer look</strong></div><span>Agent trace ↗</span></div>
          <div className="preview-products">
            <article><div className="product-visual shoe-one"><svg viewBox="0 0 120 70"><path d="M15 43c15 1 27-8 35-25 8 11 19 20 38 23l17 4c5 2 7 8 4 12H24c-9 0-13-6-9-14Z"/><path d="M26 49h76M49 27l12 8m-5-14 13 12"/></svg></div><small>EXAMPLE BRAND</small><strong>Airflow Runner</strong><footer><b>$48.00</b><span>★ 4.6</span></footer></article>
            <article><div className="product-visual shoe-two"><svg viewBox="0 0 120 70"><path d="M12 45c18-1 30-9 39-27 10 12 23 20 40 23l15 5c4 2 6 7 3 11H22c-9 0-13-6-10-12Z"/><path d="M25 50h79M52 28l12 7m-5-14 14 12"/></svg></div><small>PACE STUDIO</small><strong>Cloud Step Knit</strong><footer><b>$55.00</b><span>★ 4.4</span></footer></article>
            <article><div className="product-visual shoe-three"><svg viewBox="0 0 120 70"><path d="M14 43c14 2 27-7 38-24 8 10 20 18 38 22l16 5c4 2 6 7 3 11H23c-8 0-13-6-9-14Z"/><path d="M27 50h77M51 29l13 7m-6-14 14 11"/></svg></div><small>NORTHLINE</small><strong>Everyday Sprint</strong><footer><b>$39.00</b><span>★ 4.3</span></footer></article>
          </div>
          <div className="preview-status"><span><i/> Completed in 284 ms</span><b>Prices shown are historical catalog values</b></div>
        </div>
      </section>

      <section className="marketing-section agent-section" id="agent">
        <div className="section-heading"><span className="section-index">01 · THE AGENT</span><h2>It shops like an expert.<br />It shows its working.</h2><p>Every request becomes an inspectable route through intent, constraints, catalog search, and a grounded response.</p></div>
        <div className="agent-demo"><div className="demo-conversation"><p className="demo-user">Show me something similar, but cheaper.</p><div className="demo-answer"><span>S</span><p>I kept your running-shoe search and rating preference, then lowered the price focus. Here are the strongest catalog matches.</p></div></div><ol className="agent-steps"><li><span>01</span><div><strong>Understands follow-ups</strong><p>“Cheaper ones” keeps the product context instead of starting over.</p></div></li><li><span>02</span><div><strong>Applies hard constraints</strong><p>Budget and rating rules stay deterministic and auditable.</p></div></li><li><span>03</span><div><strong>Explains the route</strong><p>The activity rail exposes routing, tools, fallbacks, and timing.</p></div></li></ol></div>
      </section>

      <section className="marketing-section workspace-section" id="workspace">
        <div className="section-heading light"><span className="section-index">02 · THE WORKSPACE</span><h2>One place to discover, ask, and decide.</h2><p>Move from a natural-language request to product evidence without losing the thread.</p></div>
        <div className="workspace-grid"><article><span>LIVE CHAT</span><strong>Ask naturally</strong><p>Describe the item, budget, rating, or use case the same way you would to a personal shopper.</p></article><article><span>CATALOG</span><strong>Discover directly</strong><p>Browse the local Amazon Fashion dataset with stable filters, sorting, and product details.</p></article><article><span>AGENT TRACE</span><strong>Inspect every turn</strong><p>See which route ran, what tools were called, and when the system used a safe fallback.</p></article><article><span>CONTEXT</span><strong>Keep the conversation</strong><p>Persisted history lets short follow-ups refine the same shopping mission.</p></article></div>
      </section>

      <section className="marketing-section how-section" id="how">
        <div className="section-heading"><span className="section-index">03 · HOW IT WORKS</span><h2>Three steps from request to shortlist.</h2><p>The order matters: understand first, retrieve second, explain last.</p></div>
        <div className="how-grid"><article><span>01</span><div className="how-icon">Aa</div><h3>Describe what you need</h3><p>Include style, category, price, rating, or any limits that matter.</p></article><article><span>02</span><div className="how-icon">⌕</div><h3>Let the agent route</h3><p>Shopora selects the smallest useful workflow and searches only when evidence is needed.</p></article><article><span>03</span><div className="how-icon">✓</div><h3>Review the evidence</h3><p>Compare grounded candidates, historical prices, ratings, and the trace behind the reply.</p></article></div>
      </section>

      <section className="marketing-section trust-section" id="trust"><div><span className="section-index">04 · BUILT FOR TRUST</span><h2>Helpful by design.<br />Careful by default.</h2></div><div className="trust-list"><article><strong>No invented products</strong><p>Recommendations are written from catalog candidates already retrieved by deterministic tools.</p></article><article><strong>Constraints stay in code</strong><p>The language model can improve wording, but filtering and ranking remain predictable.</p></article><article><strong>Degrades gracefully</strong><p>If a model provider fails, Shopora records it and returns a deterministic response.</p></article><article><strong>Local demo sign-in</strong><p>The preview account is browser-local and clearly separated from future production authentication.</p></article></div></section>

      <section className="marketing-cta"><span>READY TO SHOP WITH CONTEXT?</span><h2>Bring your next shopping question.</h2><p>Open the sample workspace and see the agent route, retrieve, and explain.</p><Link className="marketing-primary light-button" href="/login">Sign in to Shopora <Arrow /></Link></section>
    </main>

    <footer className="marketing-footer"><Link className="marketing-brand" href="#top"><BrandMark /><span><strong>Shopora</strong><small>AGENTIC SHOPPING</small></span></Link><p>Grounded fashion discovery with an inspectable agent workflow.</p><div><a href="#agent">The agent</a><a href="#workspace">Workspace</a><a href="#how">How it works</a><Link href="/login">Sign in</Link></div><small>© 2026 Shopora · Agentic AI course project</small></footer>
  </div>;
}
