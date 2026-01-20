"""Streamlit dashboard for News and Claims Monitor."""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import and_
from sqlalchemy.orm import Session

from src.database import get_db_session
from src.models import (
    Article,
    Claim,
    ClaimGroup,
    ClaimGroupClaim,
    Cluster,
    ClusterArticle,
    Outlet,
)

# Page configuration
st.set_page_config(
    page_title="News & Claims Monitor",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="expanded",
)


def get_db() -> Session:
    """Get database session."""
    return get_db_session()


def navigate_to(page: str, cluster_id: int = None):
    """Navigate to a page, optionally with a cluster ID."""
    st.session_state.current_page = page
    if cluster_id is not None:
        st.session_state.selected_cluster_id = cluster_id


def main():
    """Main dashboard application."""
    st.title("📰 News & Claims Monitor")

    # Initialize session state for navigation
    if "selected_cluster_id" not in st.session_state:
        st.session_state.selected_cluster_id = None
    if "current_page" not in st.session_state:
        st.session_state.current_page = "Today's Stories"

    # Sidebar navigation
    st.sidebar.title("Navigation")

    page_options = ["Today's Stories", "Story Detail", "Claim Explorer"]

    # Use callbacks for navigation buttons instead of radio
    st.sidebar.markdown("---")
    if st.sidebar.button("📅 Today's Stories", use_container_width=True):
        st.session_state.current_page = "Today's Stories"
        st.rerun()

    if st.sidebar.button("📰 Story Detail", use_container_width=True):
        st.session_state.current_page = "Story Detail"
        st.rerun()

    if st.sidebar.button("💬 Claim Explorer", use_container_width=True):
        st.session_state.current_page = "Claim Explorer"
        st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.caption(f"Current: **{st.session_state.current_page}**")

    # Route to the correct page
    if st.session_state.current_page == "Today's Stories":
        show_todays_stories()
    elif st.session_state.current_page == "Story Detail":
        show_story_detail()
    elif st.session_state.current_page == "Claim Explorer":
        show_claim_explorer()


def show_todays_stories():
    """Display today's story clusters."""
    st.header("Today's Stories")

    # Date selector
    col1, col2 = st.columns([1, 3])
    with col1:
        selected_date = st.date_input(
            "Select date",
            value=date.today(),
            max_value=date.today(),
        )

    db = get_db()
    try:
        # Get clusters for selected date
        date_start = datetime.combine(selected_date, datetime.min.time())
        date_end = date_start + timedelta(days=1)

        clusters = (
            db.query(Cluster)
            .filter(
                and_(
                    Cluster.date >= date_start,
                    Cluster.date < date_end,
                )
            )
            .order_by(Cluster.article_count.desc())
            .all()
        )

        if not clusters:
            st.info(f"No story clusters found for {selected_date}")

            # Show total articles for the day
            articles_count = (
                db.query(Article)
                .filter(
                    and_(
                        Article.published_at >= date_start,
                        Article.published_at < date_end,
                    )
                )
                .count()
            )
            st.write(f"Total articles: {articles_count}")
            return

        st.write(f"Found **{len(clusters)}** story clusters")

        # Display clusters
        for cluster in clusters:
            with st.expander(
                f"🗞️ {cluster.label or 'Unnamed Story'} "
                f"({cluster.article_count} articles, {cluster.outlet_count} outlets)"
            ):
                if cluster.summary:
                    st.write(cluster.summary)

                # Get article details
                memberships = (
                    db.query(ClusterArticle)
                    .filter(ClusterArticle.cluster_id == cluster.id)
                    .all()
                )
                article_ids = [m.article_id for m in memberships]
                articles = db.query(Article).filter(Article.id.in_(article_ids)).all()

                # Show outlets
                outlets = set()
                for article in articles:
                    outlet = db.query(Outlet).get(article.outlet_id)
                    if outlet:
                        outlets.add(outlet.name)

                st.write("**Outlets:** " + ", ".join(sorted(outlets)))

                # Show articles table
                st.write("**Articles:**")
                for article in sorted(articles, key=lambda a: a.published_at or datetime.min, reverse=True)[:5]:
                    outlet = db.query(Outlet).get(article.outlet_id)
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        st.markdown(f"[{article.title}]({article.url})")
                    with col2:
                        st.caption(f"{outlet.name if outlet else 'Unknown'}")

                # Link to detail page - use callback for reliable navigation
                def go_to_story(cid=cluster.id):
                    st.session_state.selected_cluster_id = cid
                    st.session_state.current_page = "Story Detail"

                st.button(
                    f"View full story →",
                    key=f"story_{cluster.id}",
                    help="Click to see all articles and claims",
                    on_click=go_to_story,
                )

    finally:
        db.close()


def show_story_detail():
    """Display detailed view of a story cluster."""
    st.header("Story Detail")

    # Check if we came from a "View full story" button click
    selected_id = st.session_state.get("selected_cluster_id")

    if selected_id:
        # Show the selected story and provide option to change
        st.info(f"Viewing Story #{selected_id}. Use the input below to view a different story.")
        cluster_id = selected_id
        # Clear after reading so user can navigate to different stories
        st.session_state.selected_cluster_id = None
    else:
        # Manual entry mode
        cluster_id = st.number_input(
            "Enter Story/Cluster ID",
            min_value=1,
            step=1,
            value=1,
            help="Enter the cluster ID to view details",
        )

    if not cluster_id:
        st.info("Enter a cluster ID to view story details")
        return

    db = get_db()
    try:
        cluster = db.query(Cluster).get(cluster_id)

        if not cluster:
            st.error(f"Cluster #{cluster_id} not found")
            return

        # Cluster header
        st.subheader(cluster.label or f"Story #{cluster.id}")
        st.write(f"📅 Date: {cluster.date.strftime('%Y-%m-%d')}")

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Articles", cluster.article_count)
        with col2:
            st.metric("Outlets", cluster.outlet_count)
        with col3:
            st.metric("Cluster ID", cluster.id)

        if cluster.summary:
            st.write("**Summary:**")
            st.write(cluster.summary)

        st.divider()

        # Articles timeline
        st.subheader("📰 Article Timeline")

        memberships = (
            db.query(ClusterArticle)
            .filter(ClusterArticle.cluster_id == cluster.id)
            .all()
        )
        article_ids = [m.article_id for m in memberships]
        articles = db.query(Article).filter(Article.id.in_(article_ids)).all()

        # Sort by published date
        articles = sorted(articles, key=lambda a: a.published_at or datetime.min, reverse=True)

        for article in articles:
            outlet = db.query(Outlet).get(article.outlet_id)

            with st.container():
                col1, col2 = st.columns([4, 1])
                with col1:
                    st.markdown(f"**[{article.title}]({article.url})**")
                    if article.snippet:
                        st.caption(article.snippet[:200] + "..." if len(article.snippet) > 200 else article.snippet)
                with col2:
                    st.caption(outlet.name if outlet else "Unknown")
                    if article.published_at:
                        st.caption(article.published_at.strftime("%H:%M"))

                st.divider()

        # Top claims for the story
        st.subheader("💬 Top Claims")

        claims = (
            db.query(Claim)
            .filter(Claim.article_id.in_(article_ids))
            .order_by(Claim.confidence.desc())
            .limit(10)
            .all()
        )

        if claims:
            for claim in claims:
                article = next((a for a in articles if a.id == claim.article_id), None)
                outlet = db.query(Outlet).get(article.outlet_id) if article else None

                st.write(f"📌 {claim.text}")
                confidence_str = f"{claim.confidence:.2f}" if claim.confidence is not None else "N/A"
                st.caption(f"Source: {outlet.name if outlet else 'Unknown'} | Confidence: {confidence_str}")
                st.divider()
        else:
            st.info("No claims extracted for this story")

    finally:
        db.close()


def show_claim_explorer():
    """Display claim search and exploration interface."""
    st.header("Claim Explorer")

    # Search interface
    search_query = st.text_input(
        "Search claims",
        placeholder="Enter keywords to search claims...",
        help="Search for claims by text content",
    )

    col1, col2 = st.columns([1, 1])
    with col1:
        use_semantic = st.checkbox("Use semantic search", value=True)
    with col2:
        min_group_size = st.slider("Min claims in group", 1, 10, 2)

    db = get_db()
    try:
        if search_query:
            # Search for claims
            st.subheader(f"Search Results for '{search_query}'")

            if use_semantic:
                # Try semantic search
                try:
                    from sqlalchemy import text as sql_text

                    from src.processing import EmbeddingGenerator

                    embedding_gen = EmbeddingGenerator()
                    query_embedding = embedding_gen.generate_single(search_query)
                    embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

                    sql = sql_text(
                        """
                        SELECT id, 1 - (embedding <=> CAST(:embedding AS vector)) as similarity
                        FROM claims
                        WHERE embedding IS NOT NULL
                        ORDER BY embedding <=> CAST(:embedding AS vector)
                        LIMIT 20
                        """
                    )
                    result = db.execute(sql, {"embedding": embedding_str})
                    claim_data = [(row.id, row.similarity) for row in result]

                except Exception as e:
                    st.warning(f"Semantic search failed, using text search: {e}")
                    claims = (
                        db.query(Claim)
                        .filter(Claim.text.ilike(f"%{search_query}%"))
                        .limit(20)
                        .all()
                    )
                    claim_data = [(c.id, None) for c in claims]
            else:
                claims = (
                    db.query(Claim)
                    .filter(Claim.text.ilike(f"%{search_query}%"))
                    .limit(20)
                    .all()
                )
                claim_data = [(c.id, None) for c in claims]

            # Display results
            for claim_id, similarity in claim_data:
                claim = db.query(Claim).get(claim_id)
                if not claim:
                    continue

                article = db.query(Article).get(claim.article_id)
                outlet = db.query(Outlet).get(article.outlet_id) if article else None

                # Get claim group
                membership = (
                    db.query(ClaimGroupClaim)
                    .filter(ClaimGroupClaim.claim_id == claim.id)
                    .first()
                )

                with st.container():
                    st.write(f"📌 **{claim.text}**")

                    col1, col2, col3 = st.columns([2, 1, 1])
                    with col1:
                        if article:
                            st.caption(f"Source: [{outlet.name if outlet else 'Unknown'}]({article.url})")
                    with col2:
                        if similarity:
                            st.caption(f"Similarity: {similarity:.3f}")
                    with col3:
                        if membership:
                            st.caption(f"Group: #{membership.group_id}")

                    st.divider()

        else:
            # Show claim groups
            st.subheader("Claim Groups")
            st.write("Claims that appear across multiple outlets are grouped together.")

            groups = (
                db.query(ClaimGroup)
                .filter(ClaimGroup.claim_count >= min_group_size)
                .order_by(ClaimGroup.claim_count.desc())
                .limit(20)
                .all()
            )

            if not groups:
                st.info("No claim groups found with the specified minimum size")
                return

            for group in groups:
                # Get representative claim
                rep_claim = None
                if group.representative_claim_id:
                    rep_claim = db.query(Claim).get(group.representative_claim_id)

                with st.expander(
                    f"💬 {rep_claim.text[:100] if rep_claim else 'Unknown claim'}... "
                    f"({group.claim_count} similar claims)"
                ):
                    # Get all claims in group
                    memberships = (
                        db.query(ClaimGroupClaim)
                        .filter(ClaimGroupClaim.group_id == group.id)
                        .all()
                    )

                    st.write("**Outlets that repeated this claim:**")

                    outlets_seen = set()
                    for membership in memberships:
                        claim = db.query(Claim).get(membership.claim_id)
                        if not claim:
                            continue

                        article = db.query(Article).get(claim.article_id)
                        outlet = db.query(Outlet).get(article.outlet_id) if article else None

                        if outlet and outlet.name not in outlets_seen:
                            outlets_seen.add(outlet.name)
                            col1, col2 = st.columns([3, 1])
                            with col1:
                                st.markdown(f"**{outlet.name}**: [{article.title[:60]}...]({article.url})")
                            with col2:
                                if membership.similarity_score:
                                    st.caption(f"Sim: {membership.similarity_score:.3f}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
