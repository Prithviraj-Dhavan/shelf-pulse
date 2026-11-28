# scripts/sync_static.py
import re

with open("src/web/static/index.html", "r", encoding="utf-8") as f:
    content = f.read()

# light.html: default to light theme
light_content = content.replace("let isDark = savedTheme === 'dark';", "let isDark = savedTheme ? savedTheme === 'dark' : false;")
with open("src/web/static/light.html", "w", encoding="utf-8") as f:
    f.write(light_content)

# dark.html: default to dark theme
dark_content = content.replace('<html lang="en">', '<html lang="en" class="dark">')
dark_content = dark_content.replace("let isDark = savedTheme === 'dark';", "let isDark = savedTheme ? savedTheme === 'dark' : true;")
with open("src/web/static/dark.html", "w", encoding="utf-8") as f:
    f.write(dark_content)

print("Synchronized light.html and dark.html successfully.")
