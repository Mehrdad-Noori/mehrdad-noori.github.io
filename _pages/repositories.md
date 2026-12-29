---
layout: page
permalink: /repositories/
title: Repositories
description: My GitHub activity, top repositories, and contribution trophies.
nav: true
nav_order: 4
---

{% include github_summary.liquid %}

<div class="gh-repos">
  {% for repo in site.data.repositories.github_repos %}
    {% include repository/repo.liquid repository=repo %}
  {% endfor %}
</div>
