"""Alias for the skills library service."""
from .skills import *  # noqa: F401,F403
from . import skills

SKILLS = skills.SKILLS
SKILL_COUNT = skills.SKILL_COUNT
ensure_seeded = skills.ensure_seeded
seed = skills.seed
seed_skills = skills.seed_skills
seed_all = skills.seed_all
load_skills = skills.load_skills
init_skills = skills.init_skills
list_skills = skills.list_skills
search_skills = skills.search_skills
get_skill = skills.get_skill
count_skills = skills.count_skills
all_skill_names = skills.all_skill_names
