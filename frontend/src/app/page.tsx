import Link from "next/link";
import { MarketingThemeToggle } from "@/components/marketing-theme-toggle";

const Arrow = () => <span aria-hidden="true">→</span>;

function BrandMark() {
  return <span className="marketing-brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M6.7 8.1 12 5l5.3 3.1v7.8L12 19l-5.3-3.1Z"/><path d="m6.9 8.3 5.1 3 5.1-3M12 11.3V19"/></svg></span>;
}

export default function HomePage() {
  return <div className="marketing-page" id="top">
    <header className="marketing-nav">
      <Link className="marketing-brand" href="#top" aria-label="Shopora home"><BrandMark /><span><strong>Shopora</strong><small>AGENTIC SHOPPING</small></span></Link>
      <nav aria-label="Landing page navigation"><a href="#agent">The agent</a><a href="#capabilities">Capabilities</a><a href="#journey">Shopping journey</a><a href="#trust">Trust</a></nav>
      <div className="marketing-nav-actions"><MarketingThemeToggle /><Link className="marketing-primary compact" href="/login">Sign in <Arrow /></Link></div>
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
          <div className="preview-status"><span><i/> Illustrative agent run</span><b>Example products and historical price values</b></div>
        </div>
      </section>

      <section className="marketing-section agent-section" id="agent">
        <div className="section-heading"><span className="section-index">01 · THE AGENT</span><h2>It shops like an expert.<br />It shows its working.</h2><p>Every request becomes an inspectable route through intent, constraints, catalog search, and a grounded response.</p></div>
        <div className="agent-demo"><div className="demo-conversation"><span className="demo-caption">EXAMPLE CONVERSATION</span><p className="demo-user">Find running shoes under $60 with good reviews.</p><div className="demo-answer"><span>S</span><p>I searched the catalog with a $60 maximum and a 4 star rating filter. Here are the matches and the evidence for each.</p></div><p className="demo-user">Show me cheaper ones.</p><div className="demo-answer"><span>S</span><p>I kept your running-shoe context and searched again. You can inspect the route and catalog call in the activity rail.</p></div></div><ol className="agent-steps"><li><span>01</span><div><strong>Router understands the intent</strong><p>It reads the request and previous turns, then chooses search, clarification, comparison, or cart intent.</p></div></li><li><span>02</span><div><strong>Catalog agent fetches evidence</strong><p>Search routes call bounded catalog tools. The budget and rating filters run in code.</p></div></li><li><span>03</span><div><strong>Response agent explains results</strong><p>It writes from retrieved product facts, with a deterministic reply if the model is unavailable.</p></div></li><li><span>04</span><div><strong>Trace records the journey</strong><p>Each turn shows routing decisions, tool calls, timing, and fallback events.</p></div></li></ol></div>
      </section>

      <section className="marketing-section workspace-section" id="capabilities">
        <div className="section-heading light"><span className="section-index">02 · THE PLATFORM</span><h2>From discovery to a smarter shopping journey.</h2><p>One connected vision for finding, evaluating, and choosing fashion with an agent by your side.</p></div>
        <div className="workspace-grid capability-grid"><article><span>DISCOVER</span><strong>Conversational search</strong><p>Ask naturally, refine a search in follow-up turns, and keep your constraints in view.</p></article><article><span>EXPLORE</span><strong>Catalog discovery</strong><p>Browse products, filters, details, and reviews from the fashion catalog.</p></article><article><span>UNDERSTAND</span><strong>Visible agent activity</strong><p>Follow each decision, tool call, and fallback in the agent’s journey.</p></article><article><span>FIND</span><strong>Semantic discovery</strong><p>Find relevant styles even when the catalog uses different words from yours.</p></article><article><span>EVALUATE</span><strong>Budget and review insight</strong><p>Weigh value within your budget and learn from review evidence.</p></article><article><span>REMEMBER</span><strong>Missions and memory</strong><p>Carry your preferences and shopping goals across conversations.</p></article><article><span>COMPARE</span><strong>Product comparison</strong><p>Understand tradeoffs across shortlisted items with supporting facts.</p></article><article><span>DECIDE</span><strong>Considered cart actions</strong><p>Review a proposed change and confirm it before the cart is updated.</p></article></div>
      </section>

      <section className="marketing-section engine-section" id="engine">
        <div className="section-heading"><span className="section-index">03 · THE ENGINE</span><h2>Several specialists.<br />One useful answer.</h2><p>Shopora routes the task to the right work, gathers product evidence, and keeps the final answer tied to that evidence.</p></div>
        <div className="engine-flow" aria-label="Shopora agent workflow"><div className="engine-input"><small>YOUR QUESTION</small><strong>“Find a winter wedding outfit under $150.”</strong><p>Style, occasion, and budget in one request.</p></div><div className="engine-middle"><span>ROUTER AGENT</span><b>Understands intent and constraints</b><span>CATALOG TOOLS</span><b>Retrieve matching products</b><span>RESPONSE AGENT</span><b>Explains choices with evidence</b></div><div className="engine-output"><small>YOUR SHORTLIST</small><strong>Options with reasons</strong><p>Price and rating context, fit to the request, and the steps the agent took.</p></div></div>
        <p className="engine-note">The same orchestration can support budget guidance, comparisons, remembered preferences, and approval before cart actions.</p>
      </section>

      <section className="marketing-section how-section" id="how">
        <div className="section-heading"><span className="section-index">04 · HOW IT WORKS</span><h2>Three steps from request to shortlist.</h2><p>The order matters: understand first, retrieve second, explain last.</p></div>
        <div className="how-grid"><article><span>01</span><div className="how-icon">Aa</div><h3>Describe what you need</h3><p>Include style, category, price, rating, or any limits that matter.</p></article><article><span>02</span><div className="how-icon">⌕</div><h3>Let the agent route</h3><p>Shopora selects the smallest useful workflow and searches only when evidence is needed.</p></article><article><span>03</span><div className="how-icon">✓</div><h3>Review the evidence</h3><p>Compare grounded candidates, historical prices, ratings, and the trace behind the reply.</p></article></div>
      </section>

      <section className="marketing-section journey-section" id="journey"><div className="section-heading"><span className="section-index">05 · SHOPPING JOURNEY</span><h2>From “I need something” to “this is the one.”</h2><p>A shopping assistant should help with the whole decision, not only return a list of products.</p></div><div className="journey-layout"><div className="journey-question"><span>SHOPPING MISSION</span><h3>“Help me find a versatile work bag that fits my laptop and budget.”</h3><p>Shopora can use the request as a thread: find options, narrow them down, explain tradeoffs, and prepare the next action.</p></div><div className="journey-path"><article><b>01 / FIND</b><strong>Search around the need</strong><p>Start with category, use case, style, and price.</p></article><article><b>02 / REFINE</b><strong>Keep the context</strong><p>“Something lighter” updates the search without repeating the whole request.</p></article><article><b>03 / WEIGH</b><strong>Make tradeoffs clear</strong><p>Bring price, reviews, and product details into one comparison.</p></article><article><b>04 / ACT</b><strong>Stay in control</strong><p>See a proposed cart change before choosing to confirm it.</p></article></div></div></section>

      <section className="marketing-section trust-section" id="trust"><div><span className="section-index">06 · BUILT FOR TRUST</span><h2>Helpful by design.<br />Careful by default.</h2></div><div className="trust-list"><article><strong>Grounded candidates</strong><p>The assistant presents products returned by catalog tools, with historical prices labelled clearly.</p></article><article><strong>Constraints stay in code</strong><p>The language model can improve wording, while filtering and ranking remain predictable.</p></article><article><strong>Degrades gracefully</strong><p>If a model provider fails, Shopora records it and returns a deterministic response.</p></article><article><strong>Human approval for actions</strong><p>Cart changes are designed to show a proposed action and wait for confirmation.</p></article></div></section>

      <section className="marketing-cta"><span>READY TO SHOP WITH CONTEXT?</span><h2>Bring your next shopping question.</h2><p>Open the sample workspace and see the agent route, retrieve, and explain.</p><Link className="marketing-primary light-button" href="/login">Sign in to Shopora <Arrow /></Link></section>
    </main>

    <footer className="marketing-footer"><Link className="marketing-brand" href="#top"><BrandMark /><span><strong>Shopora</strong><small>AGENTIC SHOPPING</small></span></Link><p>Grounded fashion discovery with an inspectable agent workflow.</p><div><a href="#agent">The agent</a><a href="#capabilities">Capabilities</a><a href="#journey">Shopping journey</a><Link href="/login">Sign in</Link></div><small>© 2026 Shopora · Agentic AI course project</small></footer>
  </div>;
}
