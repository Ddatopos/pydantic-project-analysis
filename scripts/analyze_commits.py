"""Analyze commit.csv only. Run: python analyze_commits.py"""
import json
import re
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'commit_analysis'
OUT.mkdir(exist_ok=True)
df = pd.read_csv(ROOT / 'commit.csv', dtype=str, keep_default_na=False, encoding='utf-8-sig')
need = ['commit_hash','commit_message','author_name','author_email','committed_date','additions','deletions','changed_files','change_stats_available']
assert all(c in df for c in need), 'Missing required columns'
assert df.commit_hash.ne('').all() and df.commit_hash.is_unique, 'Duplicate or empty hashes'
df['date'] = pd.to_datetime(df.committed_date, utc=True, errors='coerce')
assert df.date.notna().all(), 'Invalid dates'
df = df.sort_values('date').reset_index(drop=True)
df['month'] = df.date.dt.strftime('%Y-%m')
df['year'] = df.date.dt.year
df['day'] = df.date.dt.strftime('%Y-%m-%d')
df['weekday'] = df.date.dt.dayofweek
df['hour'] = df.date.dt.hour
df['bot'] = df.author_name.str.contains(r'\[bot\]|\bbot\b|dependabot|renovate', case=False, regex=True) | df.author_email.str.contains(r'\[bot\]|\bbot\b|dependabot|renovate', case=False, regex=True)
df['author_id'] = df.author_email.str.strip().str.lower()
blank = df.author_id.eq('')
df.loc[blank,'author_id'] = 'name:' + df.loc[blank,'author_name'].str.strip().str.lower()

def classify(s):
    s = s.strip().lower()
    rules = [
        ('merge',r'^merg(?:e|ed)\b'),
        ('deployment',r'^deploy(?:ed|ing)?\b'),
        ('dependencies',r'^(?:build\(deps|chore\(deps|bump\b|update dependencies\b)'),
        ('fix',r'^(?:fix(?:es|ed)?\b|bugfix\b|hotfix\b|patch\b|revert\b|fix\()'),
        ('documentation',r'^(?:docs?(?:\(|:|\b)|documentation\b|readme\b)'),
        ('tests',r'^(?:test(?:s|ing)?(?:\(|:|\b)|add tests?\b)'),
        ('refactor',r'^(?:refactor(?:\(|:|\b)|cleanup\b|clean up\b)'),
        ('feature',r'^(?:feat(?:ure)?(?:\(|:|\b)|add\b|implement\b|support\b|introduce\b)'),
        ('maintenance',r'^(?:ci(?:\(|:|\b)|build(?:\(|:|\b)|chore(?:\(|:|\b))'),
    ]
    return next((name for name, pattern in rules if re.search(pattern,s)), 'unclassified')

df['category'] = df.commit_message.map(classify)
df['deployment'] = df.category.eq('deployment')
monthly = df.groupby('month').agg(total=('commit_hash','size'),bots=('bot','sum'),deployments=('deployment','sum'),authors=('author_id','nunique')).reset_index()
monthly['human'] = monthly.total-monthly.bots
monthly['human_without_deployments'] = df.loc[~df.bot & ~df.deployment].groupby('month').size().reindex(monthly.month,fill_value=0).to_numpy()
monthly['three_month_mean'] = monthly.total.rolling(3,min_periods=1).mean().round(2)
monthly.to_csv(OUT/'monthly_activity.csv',index=False,encoding='utf-8-sig')
yearly = df.groupby('year').agg(total=('commit_hash','size'),bots=('bot','sum'),deployments=('deployment','sum'),authors=('author_id','nunique')).reset_index()
yearly.to_csv(OUT/'yearly_activity.csv',index=False,encoding='utf-8-sig')
daily = df.groupby('day').size().rename('commits').reset_index()
daily.to_csv(OUT/'daily_activity.csv',index=False,encoding='utf-8-sig')
weekly = df.groupby(df.date.dt.tz_localize(None).dt.to_period('W-SUN').astype(str)).size().rename('commits').reset_index().rename(columns={'date':'week_utc'})
weekly.to_csv(OUT/'weekly_activity.csv',index=False,encoding='utf-8-sig')
heat = pd.crosstab(df.weekday,df.hour).reindex(index=range(7),columns=range(24),fill_value=0)
heat.reset_index().to_csv(OUT/'weekday_hour_utc.csv',index=False,encoding='utf-8-sig')
authors = df.groupby('author_id').agg(commits=('commit_hash','size'),first=('date','min'),last=('date','max'),active_months=('month','nunique'),names=('author_name',lambda x:' | '.join(sorted(set(x))))).reset_index().sort_values('commits',ascending=False)
authors['first'] = authors['first'].dt.strftime('%Y-%m-%d')
authors['last'] = authors['last'].dt.strftime('%Y-%m-%d')
authors.to_csv(OUT/'author_activity.csv',index=False,encoding='utf-8-sig')
new = df.groupby('author_id').month.min().value_counts().reindex(monthly.month,fill_value=0).rename_axis('month').reset_index(name='new_authors')
new.to_csv(OUT/'new_authors_by_month.csv',index=False,encoding='utf-8-sig')
cats = df.category.value_counts().rename_axis('category').reset_index(name='commits')
cats['share_pct'] = (cats.commits/len(df)*100).round(2)
cats.to_csv(OUT/'message_categories.csv',index=False,encoding='utf-8-sig')
pd.crosstab(df.month,df.category).to_csv(OUT/'categories_by_month.csv',encoding='utf-8-sig')
gaps = df.date.diff().dt.total_seconds().dropna()/3600
lengths = df.commit_message.str.split('\n').str[0].str.len()
summary = dict(commits=len(df),first=df.date.min().isoformat(),last=df.date.max().isoformat(),author_names=df.author_name.nunique(),author_emails=df.author_email.nunique(),author_ids=df.author_id.nunique(),bots=int(df.bot.sum()),deployments=int(df.deployment.sum()),human_without_deployments=int((~df.bot & ~df.deployment).sum()),top_10_author_share_pct=round(authors.head(10).commits.sum()/len(df)*100,2),one_commit_authors=int((authors.commits==1).sum()),active_12_month_authors=int((authors.active_months>=12).sum()),unclassified=int((df.category=='unclassified').sum()),median_first_line_chars=float(lengths.median()),short_first_lines_under_10_chars=int((lengths<10).sum()),median_gap_hours=round(float(gaps.median()),2),active_days=len(daily),peak_day=daily.loc[daily.commits.idxmax(),'day'],peak_day_commits=int(daily.commits.max()),peak_month=monthly.loc[monthly.total.idxmax(),'month'],peak_month_commits=int(monthly.total.max()),change_stats_available=df.change_stats_available.value_counts().to_dict(),change_stat_values={c:df[c].unique().tolist()[:10] for c in ['additions','deletions','changed_files']},missing={c:int(df[c].str.strip().eq('').sum()) for c in need},timezone='UTC')
(OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')

def save(name):
    plt.tight_layout();plt.savefig(OUT/name,dpi=160,bbox_inches='tight');plt.close()
plt.figure(figsize=(12,5))
for col,label in [('total','All'),('human_without_deployments','Human excluding deployments'),('three_month_mean','3-month mean')]: plt.plot(monthly.month,monthly[col],label=label)
plt.xticks(range(0,len(monthly),3),monthly.month.iloc[::3],rotation=45);plt.ylabel('Commits');plt.title('Monthly commit activity (UTC)');plt.legend();save('monthly_activity.png')
plt.figure(figsize=(12,4));plt.imshow(heat,aspect='auto',cmap='Blues');plt.yticks(range(7),['Mon','Tue','Wed','Thu','Fri','Sat','Sun']);plt.xticks(range(24));plt.xlabel('Hour (UTC)');plt.title('Commit timing');plt.colorbar(label='Commits');save('weekday_hour_utc.png')
top=authors.head(15).iloc[::-1];plt.figure(figsize=(10,6));plt.barh(top.names.str.slice(0,28),top.commits);plt.xlabel('Commits');plt.title('Top 15 author identities by email');save('top_authors.png')
plt.figure(figsize=(10,5));plt.bar(cats.category,cats.commits);plt.xticks(rotation=35,ha='right');plt.ylabel('Commits');plt.title('Commit message categories');save('message_categories.png')
plt.figure(figsize=(12,4));plt.plot(monthly.month,monthly.authors,label='Active authors');plt.plot(new.month,new.new_authors,label='New author identities');plt.xticks(range(0,len(monthly),3),monthly.month.iloc[::3],rotation=45);plt.ylabel('Authors');plt.legend();plt.title('Author activity');save('author_trends.png')
print(json.dumps(summary,ensure_ascii=False,indent=2))
