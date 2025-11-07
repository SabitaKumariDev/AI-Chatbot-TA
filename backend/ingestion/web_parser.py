from typing import List, Dict, Optional
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
import re

def is_allowed_by_robots_txt(url: str) -> bool:
    """
    Simple robots.txt check (basic implementation).
    """
    try:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        response = requests.get(robots_url, timeout=5)
        if response.status_code == 200:
            # Basic check for Disallow rules
            if 'Disallow: /' in response.text:
                return False
        return True
    except:
        return True  # If robots.txt unavailable, allow

def extract_text_from_url(url: str, allowed_domains: Optional[List[str]] = None) -> List[Dict]:
    """
    Extract text from a URL with basic content extraction.
    Returns list of dicts with text and metadata.
    """
    chunks = []
    
    try:
        # Check domain whitelist
        if allowed_domains:
            parsed = urlparse(url)
            if not any(domain in parsed.netloc for domain in allowed_domains):
                raise Exception(f'Domain {parsed.netloc} not in allowed list')
        
        # Check robots.txt
        if not is_allowed_by_robots_txt(url):
            raise Exception(f'URL {url} disallowed by robots.txt')
        
        # Fetch content
        response = requests.get(url, timeout=10, headers={
            'User-Agent': 'ClassroomRAG-Bot/1.0'
        })
        response.raise_for_status()
        
        # Parse HTML
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Remove script and style elements
        for script in soup(['script', 'style']):
            script.decompose()
        
        # Get title
        title = soup.title.string if soup.title else url
        
        # Extract main content
        # Try to find main content areas
        main_content = soup.find('main') or soup.find('article') or soup.find('body')
        
        if main_content:
            # Extract text from headings and paragraphs
            current_heading = None
            para_index = 0
            
            for element in main_content.find_all(['h1', 'h2', 'h3', 'h4', 'p']):
                text = element.get_text(strip=True)
                if not text:
                    continue
                
                if element.name in ['h1', 'h2', 'h3', 'h4']:
                    current_heading = text
                
                # Get element ID for anchoring
                element_id = element.get('id', '')
                anchor = f"#{element_id}" if element_id else None
                
                chunks.append({
                    'text': text,
                    'heading': current_heading,
                    'section': element.name,
                    'paragraph_index': para_index,
                    'source_type': 'web',
                    'url': url + (anchor if anchor else ''),
                    'title': title
                })
                para_index += 1
        
    except Exception as e:
        raise Exception(f'Error crawling URL {url}: {str(e)}')
    
    return chunks
