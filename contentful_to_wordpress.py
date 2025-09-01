#!/usr/bin/env python3
"""
Contentful to WordPress Migration Script

This script connects to Contentful, retrieves all content entries,
and publishes them to WordPress using Application Password authentication.

Requirements:
- contentful
- requests
- python-dotenv

Install with: pip install contentful requests python-dotenv
"""

import os
import sys
import json
import base64
import requests
import logging
from datetime import datetime
from typing import Dict, List, Optional, Any
from urllib.parse import urljoin

try:
    import contentful
    from dotenv import load_dotenv
except ImportError as e:
    print(f"Missing required package: {e}")
    print("Please install required packages: pip install contentful requests python-dotenv")
    sys.exit(1)

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('contentful_to_wordpress.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

class ContentfulToWordPress:
    """Main class for migrating content from Contentful to WordPress"""
    
    def __init__(self):
        """Initialize the migration tool with configuration"""
        self.contentful_space_id = os.getenv('CONTENTFUL_SPACE_ID')
        self.contentful_access_token = os.getenv('CONTENTFUL_ACCESS_TOKEN')
        self.contentful_environment = os.getenv('CONTENTFUL_ENVIRONMENT', 'master')
        
        self.wordpress_url = os.getenv('WORDPRESS_URL')
        self.wordpress_username = os.getenv('WORDPRESS_USERNAME')
        self.wordpress_app_password = os.getenv('WORDPRESS_APP_PASSWORD')
        
        # Validate required environment variables
        self._validate_config()
        
        # Initialize Contentful client
        self.contentful_client = contentful.Client(
            self.contentful_space_id,
            self.contentful_access_token,
            environment=self.contentful_environment
        )
        
        # WordPress API endpoints
        self.wp_posts_url = urljoin(self.wordpress_url, '/wp-json/wp/v2/posts')
        self.wp_media_url = urljoin(self.wordpress_url, '/wp-json/wp/v2/media')
        self.wp_categories_url = urljoin(self.wordpress_url, '/wp-json/wp/v2/categories')
        self.wp_tags_url = urljoin(self.wordpress_url, '/wp-json/wp/v2/tags')
        
        # Create authentication header for WordPress
        self.wp_auth_header = self._create_wp_auth_header()
        
        # Cache for WordPress entities
        self.wp_categories_cache = {}
        self.wp_tags_cache = {}
        
    def _validate_config(self):
        """Validate that all required environment variables are set"""
        required_vars = {
            'CONTENTFUL_SPACE_ID': self.contentful_space_id,
            'CONTENTFUL_ACCESS_TOKEN': self.contentful_access_token,
            'WORDPRESS_URL': self.wordpress_url,
            'WORDPRESS_USERNAME': self.wordpress_username,
            'WORDPRESS_APP_PASSWORD': self.wordpress_app_password
        }
        
        missing_vars = [var for var, value in required_vars.items() if not value]
        
        if missing_vars:
            logger.error(f"Missing required environment variables: {', '.join(missing_vars)}")
            logger.error("Please set these variables in your .env file or environment")
            sys.exit(1)
    
    def _create_wp_auth_header(self) -> str:
        """Create WordPress authentication header using Application Password"""
        credentials = f"{self.wordpress_username}:{self.wordpress_app_password}"
        encoded_credentials = base64.b64encode(credentials.encode()).decode()
        return f"Basic {encoded_credentials}"
    
    def _make_wp_request(self, method: str, url: str, data: Optional[Dict] = None) -> requests.Response:
        """Make authenticated request to WordPress API"""
        headers = {
            'Authorization': self.wp_auth_header,
            'Content-Type': 'application/json',
            'User-Agent': 'Contentful-to-WordPress-Migration/1.0'
        }
        
        try:
            if method.upper() == 'GET':
                response = requests.get(url, headers=headers)
            elif method.upper() == 'POST':
                response = requests.post(url, headers=headers, json=data)
            elif method.upper() == 'PUT':
                response = requests.put(url, headers=headers, json=data)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            response.raise_for_status()
            return response
            
        except requests.exceptions.RequestException as e:
            logger.error(f"WordPress API request failed: {e}")
            if hasattr(e, 'response') and e.response is not None:
                logger.error(f"Response content: {e.response.text}")
            raise
    
    def get_contentful_entries(self, content_type: Optional[str] = None) -> List[Any]:
        """Retrieve all entries from Contentful with pagination support"""
        logger.info(f"Fetching entries from Contentful (content_type: {content_type or 'all'})")
        
        try:
            all_entries = []
            skip = 0
            limit = 100  # Contentful API limit per request
            total_retrieved = 0
            
            while True:
                # Build query parameters
                query_params = {
                    'skip': skip,
                    'limit': limit
                }
                
                if content_type:
                    query_params['content_type'] = content_type
                
                # Fetch entries for this page
                entries = self.contentful_client.entries(query_params)
                page_count = len(entries)
                
                if page_count == 0:
                    # No more entries
                    break
                
                all_entries.extend(entries)
                total_retrieved += page_count
                skip += limit
                
                logger.info(f"Retrieved page {skip//limit}: {page_count} entries (total so far: {total_retrieved})")
                
                # If we got fewer entries than the limit, we've reached the end
                if page_count < limit:
                    break
            
            logger.info(f"Retrieved {total_retrieved} total entries from Contentful")
            return all_entries
            
        except Exception as e:
            logger.error(f"Failed to fetch Contentful entries: {e}")
            raise
    
    def upload_media_to_wordpress(self, media_url: str, filename: str, alt_text: str = "") -> Optional[int]:
        """Upload media file to WordPress and return media ID"""
        logger.info(f"Uploading media: {filename}")
        
        try:
            # Ensure URL has proper scheme
            if media_url.startswith('//'):
                media_url = 'https:' + media_url
            elif media_url.startswith('https:////'):
                media_url = media_url.replace('https:////', 'https://')
            
            # Download the media file
            media_response = requests.get(media_url)
            media_response.raise_for_status()
            
            # Prepare multipart form data
            files = {
                'file': (filename, media_response.content, media_response.headers.get('content-type', 'application/octet-stream'))
            }
            
            data = {
                'alt_text': alt_text,
                'title': filename
            }
            
            # Upload to WordPress
            headers = {'Authorization': self.wp_auth_header}
            response = requests.post(self.wp_media_url, files=files, data=data, headers=headers)
            
            if response.status_code != 201:
                logger.error(f"WordPress media upload failed with status {response.status_code}: {response.text}")
                return None
                
            media_data = response.json()
            logger.info(f"Successfully uploaded media: {filename} (ID: {media_data['id']})")
            return media_data['id']
            
        except Exception as e:
            logger.error(f"Failed to upload media {filename}: {e}")
            return None
    
    def get_or_create_wp_category(self, category_name: str) -> Optional[int]:
        """Get existing WordPress category or create new one"""
        if category_name in self.wp_categories_cache:
            return self.wp_categories_cache[category_name]
        
        try:
            # Check if category exists
            response = self._make_wp_request('GET', f"{self.wp_categories_url}?search={category_name}")
            categories = response.json()
            
            for category in categories:
                if category['name'].lower() == category_name.lower():
                    self.wp_categories_cache[category_name] = category['id']
                    return category['id']
            
            # Create new category
            category_data = {
                'name': category_name,
                'slug': category_name.lower().replace(' ', '-')
            }
            
            response = self._make_wp_request('POST', self.wp_categories_url, category_data)
            category = response.json()
            
            self.wp_categories_cache[category_name] = category['id']
            logger.info(f"Created new category: {category_name} (ID: {category['id']})")
            return category['id']
            
        except Exception as e:
            logger.error(f"Failed to get/create category {category_name}: {e}")
            return None
    
    def get_or_create_wp_tag(self, tag_name: str) -> Optional[int]:
        """Get existing WordPress tag or create new one"""
        if tag_name in self.wp_tags_cache:
            return self.wp_tags_cache[tag_name]
        
        try:
            # Check if tag exists
            response = self._make_wp_request('GET', f"{self.wp_tags_url}?search={tag_name}")
            tags = response.json()
            
            for tag in tags:
                if tag['name'].lower() == tag_name.lower():
                    self.wp_tags_cache[tag_name] = tag['id']
                    return tag['id']
            
            # Create new tag
            tag_data = {
                'name': tag_name,
                'slug': tag_name.lower().replace(' ', '-')
            }
            
            response = self._make_wp_request('POST', self.wp_tags_url, tag_data)
            tag = response.json()
            
            self.wp_tags_cache[tag_name] = tag['id']
            logger.info(f"Created new tag: {tag_name} (ID: {tag['id']})")
            return tag['id']
            
        except Exception as e:
            logger.error(f"Failed to get/create tag {tag_name}: {e}")
            return None
    
    def convert_contentful_entry_to_wp_post(self, entry: Any) -> Dict[str, Any]:
        """Convert Contentful entry to WordPress post format"""
        # Handle both dict and object sys
        if isinstance(entry.sys, dict):
            entry_id = entry.sys.get('id', 'unknown')
            # Handle content_type as Link object
            content_type_id = 'unknown'
            if 'content_type' in entry.sys:
                ct = entry.sys['content_type']
                if hasattr(ct, 'sys') and hasattr(ct.sys, 'id'):
                    content_type_id = ct.sys.id
        else:
            entry_id = entry.sys.id if hasattr(entry.sys, 'id') else 'unknown'
            content_type_id = 'unknown'
            if hasattr(entry.sys, 'content_type') and entry.sys.content_type:
                # Handle content_type as Link object
                ct = entry.sys.content_type
                if hasattr(ct, 'sys') and hasattr(ct.sys, 'id'):
                    content_type_id = ct.sys.id
                elif hasattr(ct, 'id'):
                    content_type_id = ct.id
        
        logger.info(f"Converting Contentful entry: {entry_id}")
        
        # Handle featured image first
        featured_image_id = self._extract_featured_image(entry)
        
        # Extract basic post data
        # Skip first image in content if we have a featured image
        skip_first_image = featured_image_id is not None
        post_data = {
            'title': self._extract_title(entry),
            'content': self._extract_content(entry, skip_first_image),
            'excerpt': self._extract_excerpt(entry),
            'status': 'publish',
            'date': self._extract_date(entry),
            'slug': self._extract_slug(entry)
        }
        
        # Set featured image
        if featured_image_id:
            post_data['featured_media'] = featured_image_id
        
        # Handle categories
        categories = self._extract_categories(entry)
        if categories:
            post_data['categories'] = categories
        
        # Handle tags
        tags = self._extract_tags(entry)
        if tags:
            post_data['tags'] = tags
        
        # Add custom fields/metadata
        post_data['meta'] = {
            'contentful_entry_id': entry_id,
            'contentful_content_type': content_type_id,
            'migration_date': datetime.now().isoformat()
        }
        
        return post_data
    
    def _extract_title(self, entry: Any) -> str:
        """Extract title from Contentful entry"""
        # Try common title fields
        title_fields = ['title', 'name', 'headline', 'subject']
        
        for field in title_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    return str(value)
        
        # Fallback to entry ID
        return entry.sys.get('id', 'Untitled')
    
    def _extract_content(self, entry: Any, skip_first_image: bool = False) -> str:
        """Extract content from Contentful entry"""
        # Try common content fields
        content_fields = ['content', 'body', 'description', 'text', 'html']
        
        for field in content_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    # Handle rich text fields (Contentful rich text structure)
                    if isinstance(value, dict) and 'nodeType' in value:
                        return self._convert_rich_text_to_html(value, skip_first_image)
                    # Handle rich text objects with content attribute
                    elif hasattr(value, 'content'):
                        return self._convert_rich_text_to_html(value, skip_first_image)
                    return str(value)
        
        return ""
    
    def _extract_excerpt(self, entry: Any) -> str:
        """Extract excerpt from Contentful entry"""
        # Try common excerpt fields
        excerpt_fields = ['excerpt', 'summary', 'description', 'intro']
        
        for field in excerpt_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    return str(value)
        
        # Generate excerpt from content
        content = self._extract_content(entry)
        if content:
            # Remove HTML tags and limit length
            import re
            clean_content = re.sub(r'<[^>]+>', '', content)
            return clean_content[:160] + "..." if len(clean_content) > 160 else clean_content
        
        return ""
    
    def _extract_date(self, entry: Any) -> str:
        """Extract date from Contentful entry"""
        # Try to get created or updated date
        created_date = None
        updated_date = None
        
        # Handle both dict and object sys
        if isinstance(entry.sys, dict):
            created_date = entry.sys.get('created_at')
            updated_date = entry.sys.get('updated_at')
        else:
            if hasattr(entry.sys, 'created_at'):
                created_date = entry.sys.created_at
            if hasattr(entry.sys, 'updated_at'):
                updated_date = entry.sys.updated_at
        
        # Try custom date fields
        date_fields = ['date', 'published_date', 'publish_date']
        for field in date_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    return value
        
        # Use created date as fallback and ensure it's a string
        date_to_use = created_date or updated_date or datetime.now()
        if hasattr(date_to_use, 'isoformat'):
            return date_to_use.isoformat()
        return str(date_to_use)
    
    def _extract_slug(self, entry: Any) -> str:
        """Extract slug from Contentful entry"""
        # Try slug field first
        if hasattr(entry, 'slug') and entry.slug:
            return str(entry.slug)
        
        # Generate slug from title
        title = self._extract_title(entry)
        import re
        slug = re.sub(r'[^a-zA-Z0-9\s-]', '', title.lower())
        slug = re.sub(r'\s+', '-', slug.strip())
        return slug[:50]  # Limit slug length
    
    def _extract_featured_image(self, entry: Any) -> Optional[int]:
        """Extract and upload featured image from Contentful entry"""
        # Try common image fields
        image_fields = ['featured_image', 'image', 'hero_image', 'thumbnail']
        
        for field in image_fields:
            if hasattr(entry, field):
                image = getattr(entry, field)
                if image:
                    return self._process_image_field(image)
        
        return None
    
    def _process_image_field(self, image_field: Any) -> Optional[int]:
        """Process Contentful image field and upload to WordPress"""
        try:
            # Handle Contentful Asset objects
            if hasattr(image_field, 'url'):
                # Single image - url is a method, not a property
                image_url = image_field.url()
                # Ensure URL has proper scheme
                if image_url.startswith('//'):
                    image_url = 'https:' + image_url
                elif image_url.startswith('https:////'):
                    image_url = image_url.replace('https:////', 'https://')
                
                # Extract filename from URL or use title/fallback
                filename = None
                if hasattr(image_field, 'title') and image_field.title:
                    filename = image_field.title
                elif hasattr(image_field, 'filename') and image_field.filename:
                    filename = image_field.filename
                else:
                    # Extract from URL
                    import os
                    from urllib.parse import urlparse
                    parsed_url = urlparse(image_url)
                    filename = os.path.basename(parsed_url.path)
                    if not filename or '.' not in filename:
                        filename = f"image_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
                
                # Get alt text
                alt_text = ''
                if hasattr(image_field, 'alt') and image_field.alt:
                    alt_text = image_field.alt
                elif hasattr(image_field, 'title') and image_field.title:
                    alt_text = image_field.title
                
                return self.upload_media_to_wordpress(image_url, filename, alt_text)
            
            # Handle lists of images
            elif isinstance(image_field, list) and len(image_field) > 0:
                # Multiple images - use first one
                return self._process_image_field(image_field[0])
            
            # Handle Contentful Link objects (unresolved references)
            elif hasattr(image_field, 'sys') and hasattr(image_field.sys, 'type'):
                if image_field.sys.type == 'Link':
                    logger.warning("Found unresolved Link object for image - skipping")
                    return None
                
        except Exception as e:
            logger.error(f"Failed to process image field: {e}")
        
        return None
    
    def _extract_categories(self, entry: Any) -> List[int]:
        """Extract categories from Contentful entry"""
        categories = []
        
        # Try common category fields
        category_fields = ['categories', 'category', 'tags', 'topics']
        
        for field in category_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    if isinstance(value, list):
                        for item in value:
                            if hasattr(item, 'name'):
                                cat_id = self.get_or_create_wp_category(item.name)
                                if cat_id:
                                    categories.append(cat_id)
                            elif isinstance(item, str):
                                cat_id = self.get_or_create_wp_category(item)
                                if cat_id:
                                    categories.append(cat_id)
                    elif hasattr(value, 'name'):
                        cat_id = self.get_or_create_wp_category(value.name)
                        if cat_id:
                            categories.append(cat_id)
                    elif isinstance(value, str):
                        cat_id = self.get_or_create_wp_category(value)
                        if cat_id:
                            categories.append(cat_id)
        
        return list(set(categories))  # Remove duplicates
    
    def _extract_tags(self, entry: Any) -> List[int]:
        """Extract tags from Contentful entry"""
        tags = []
        
        # Try common tag fields
        tag_fields = ['tags', 'tag', 'keywords', 'labels']
        
        for field in tag_fields:
            if hasattr(entry, field):
                value = getattr(entry, field)
                if value:
                    if isinstance(value, list):
                        for item in value:
                            if hasattr(item, 'name'):
                                tag_id = self.get_or_create_wp_tag(item.name)
                                if tag_id:
                                    tags.append(tag_id)
                            elif isinstance(item, str):
                                tag_id = self.get_or_create_wp_tag(item)
                                if tag_id:
                                    tags.append(tag_id)
                    elif hasattr(value, 'name'):
                        tag_id = self.get_or_create_wp_tag(value.name)
                        if tag_id:
                            tags.append(tag_id)
                    elif isinstance(value, str):
                        tag_id = self.get_or_create_wp_tag(value)
                        if tag_id:
                            tags.append(tag_id)
        
        return list(set(tags))  # Remove duplicates
    
    def _convert_rich_text_to_html(self, rich_text: Any, skip_first_image: bool = False) -> str:
        """Convert Contentful rich text to HTML"""
        try:
            # Handle dictionary format (most common)
            if isinstance(rich_text, dict):
                if 'content' in rich_text:
                    return self._process_rich_text_content(rich_text['content'], skip_first_image)
                else:
                    return str(rich_text)
            # Handle object format
            elif hasattr(rich_text, 'content'):
                return self._process_rich_text_content(rich_text.content, skip_first_image)
            else:
                return str(rich_text)
        except Exception as e:
            logger.error(f"Failed to convert rich text to HTML: {e}")
            return str(rich_text)
    
    def _process_rich_text_content(self, content: List[Dict], skip_first_image: bool = False) -> str:
        """Process rich text content and convert to HTML"""
        html_parts = []
        first_image_processed = False
        
        for node in content:
            node_type = node.get('nodeType', '')
            
            if node_type == 'paragraph':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<p>{text}</p>")
            elif node_type == 'heading-1':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h1>{text}</h1>")
            elif node_type == 'heading-2':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h2>{text}</h2>")
            elif node_type == 'heading-3':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h3>{text}</h3>")
            elif node_type == 'heading-4':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h4>{text}</h4>")
            elif node_type == 'heading-5':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h5>{text}</h5>")
            elif node_type == 'heading-6':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<h6>{text}</h6>")
            elif node_type == 'unordered-list':
                html_parts.append(self._process_list(node, 'ul'))
            elif node_type == 'ordered-list':
                html_parts.append(self._process_list(node, 'ol'))
            elif node_type == 'embedded-asset-block':
                # Handle embedded assets (images, etc.)
                if skip_first_image and not first_image_processed:
                    # Skip the first image if it's being used as featured image
                    first_image_processed = True
                    logger.info("Skipping first embedded image as it will be used as featured image")
                else:
                    asset_html = self._process_embedded_asset(node)
                    if asset_html:
                        html_parts.append(asset_html)
            elif node_type == 'blockquote':
                text = self._extract_text_from_node(node)
                if text.strip():
                    html_parts.append(f"<blockquote>{text}</blockquote>")
            elif node_type == 'hr':
                html_parts.append('<hr>')
        
        return '\n'.join(html_parts)
    
    def _extract_text_from_node(self, node: Dict) -> str:
        """Extract text content from any node (paragraph, heading, etc.)"""
        if 'content' not in node:
            return ""
        
        text_parts = []
        for content_node in node['content']:
            text_parts.append(self._process_content_node(content_node))
        
        return ''.join(text_parts)
    
    def _process_content_node(self, node: Dict) -> str:
        """Process individual content nodes (text, hyperlink, etc.)"""
        node_type = node.get('nodeType', '')
        
        if node_type == 'text':
            text = node.get('value', '')
            marks = node.get('marks', [])
            
            # Apply formatting
            for mark in marks:
                mark_type = mark.get('type', '')
                if mark_type == 'bold':
                    text = f"<strong>{text}</strong>"
                elif mark_type == 'italic':
                    text = f"<em>{text}</em>"
                elif mark_type == 'underline':
                    text = f"<u>{text}</u>"
                elif mark_type == 'code':
                    text = f"<code>{text}</code>"
            
            return text
            
        elif node_type == 'hyperlink':
            # Process hyperlink
            link_text = ""
            if 'content' in node:
                for content_node in node['content']:
                    link_text += self._process_content_node(content_node)
            
            url = node.get('data', {}).get('uri', '#')
            return f'<a href="{url}">{link_text}</a>'
        
        elif node_type == 'embedded-asset-inline':
            # Handle inline embedded assets
            return self._process_embedded_asset(node)
        
        else:
            # For other node types, try to extract text recursively
            if 'content' in node:
                result = ""
                for content_node in node['content']:
                    result += self._process_content_node(content_node)
                return result
            
        return ""
    
    def _process_list(self, list_node: Dict, list_type: str) -> str:
        """Process list nodes and convert to HTML"""
        if 'content' not in list_node:
            return ""
        
        items = []
        for item in list_node['content']:
            if item.get('nodeType') == 'list-item':
                # Extract text from the list item
                text = self._extract_text_from_node(item)
                if text.strip():
                    items.append(f"<li>{text}</li>")
        
        return f"<{list_type}>{''.join(items)}</{list_type}>" if items else ""
    
    def _process_embedded_asset(self, node: Dict) -> str:
        """Process embedded asset nodes (images, etc.)"""
        try:
            # Get the target asset from the node data
            target = node.get('data', {}).get('target')
            if not target:
                logger.warning("No target found in embedded asset block")
                return ""
            
            # Check if it's an asset (has url property)
            if hasattr(target, 'url'):
                # It's an image asset - upload it to WordPress
                image_url = target.url()
                
                # Ensure URL has proper scheme
                if image_url.startswith('//'):
                    image_url = 'https:' + image_url
                elif image_url.startswith('https:////'):
                    image_url = image_url.replace('https:////', 'https://')
                
                # Extract filename
                filename = None
                if hasattr(target, 'title') and target.title:
                    filename = target.title
                elif hasattr(target, 'filename') and target.filename:
                    filename = target.filename
                else:
                    # Extract from URL
                    import os
                    from urllib.parse import urlparse
                    parsed_url = urlparse(image_url)
                    filename = os.path.basename(parsed_url.path)
                    if not filename or '.' not in filename:
                        filename = f"embedded_image_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
                
                # Get alt text
                alt_text = ''
                if hasattr(target, 'alt') and target.alt:
                    alt_text = target.alt
                elif hasattr(target, 'title') and target.title:
                    alt_text = target.title
                
                # Upload to WordPress
                media_id = self.upload_media_to_wordpress(image_url, filename, alt_text)
                
                if media_id:
                    # Get the WordPress media URL
                    try:
                        media_response = self._make_wp_request('GET', f"{self.wp_media_url}/{media_id}")
                        media_data = media_response.json()
                        media_url = media_data.get('source_url', '')
                        
                        if media_url:
                            return f'<img src="{media_url}" alt="{alt_text}" />'
                        else:
                            logger.warning(f"Could not get media URL for uploaded asset {media_id}")
                            return f'<p><em>[Image uploaded but URL not available]</em></p>'
                    except Exception as e:
                        logger.error(f"Failed to get media URL for asset {media_id}: {e}")
                        return f'<p><em>[Image uploaded but URL retrieval failed]</em></p>'
                else:
                    logger.warning(f"Failed to upload embedded asset: {filename}")
                    return f'<p><em>[Failed to upload image: {filename}]</em></p>'
            
            else:
                # Not an image asset, return placeholder
                logger.info("Embedded asset is not an image, returning placeholder")
                return '<p><em>[Embedded Asset - Non-image]</em></p>'
                
        except Exception as e:
            logger.error(f"Failed to process embedded asset: {e}")
            return '<p><em>[Embedded Asset - Error]</em></p>'
    
    def create_wordpress_post(self, post_data: Dict[str, Any]) -> Optional[int]:
        """Create a new WordPress post"""
        try:
            response = self._make_wp_request('POST', self.wp_posts_url, post_data)
            post = response.json()
            
            logger.info(f"Successfully created WordPress post: {post['title']['rendered']} (ID: {post['id']})")
            return post['id']
            
        except Exception as e:
            logger.error(f"Failed to create WordPress post: {e}")
            return None
    
    def migrate_content(self, content_type: Optional[str] = None, limit: Optional[int] = None) -> Dict[str, Any]:
        """Main migration function"""
        logger.info("Starting Contentful to WordPress migration")
        
        # Get Contentful entries
        entries = self.get_contentful_entries(content_type)
        
        if limit:
            entries = entries[:limit]
        
        results = {
            'total_entries': len(entries),
            'successful_migrations': 0,
            'failed_migrations': 0,
            'migrated_posts': [],
            'errors': []
        }
        
        for i, entry in enumerate(entries, 1):
            try:
                # Handle both dict and object sys
                if isinstance(entry.sys, dict):
                    entry_id = entry.sys.get('id', 'unknown')
                else:
                    entry_id = entry.sys.id if hasattr(entry.sys, 'id') else 'unknown'
                
                # Show progress every 10 entries or for the first few
                if i <= 5 or i % 10 == 0 or i == len(entries):
                    logger.info(f"Processing entry {i}/{len(entries)}: {entry_id}")
                else:
                    logger.debug(f"Processing entry {i}/{len(entries)}: {entry_id}")
                
                # Convert entry to WordPress post format
                post_data = self.convert_contentful_entry_to_wp_post(entry)
                
                # Create WordPress post
                wp_post_id = self.create_wordpress_post(post_data)
                
                if wp_post_id:
                    results['successful_migrations'] += 1
                    results['migrated_posts'].append({
                        'contentful_id': entry_id,
                        'wordpress_id': wp_post_id,
                        'title': post_data['title']
                    })
                else:
                    results['failed_migrations'] += 1
                    results['errors'].append({
                        'contentful_id': entry_id,
                        'error': 'Failed to create WordPress post'
                    })
                
                # Show progress summary every 50 entries
                if i % 50 == 0:
                    logger.info(f"Progress: {i}/{len(entries)} entries processed. Success: {results['successful_migrations']}, Failed: {results['failed_migrations']}")
                
            except Exception as e:
                # Handle both dict and object sys
                if isinstance(entry.sys, dict):
                    entry_id = entry.sys.get('id', 'unknown')
                else:
                    entry_id = entry.sys.id if hasattr(entry.sys, 'id') else 'unknown'
                
                logger.error(f"Failed to migrate entry {entry_id}: {e}")
                results['failed_migrations'] += 1
                results['errors'].append({
                    'contentful_id': entry_id,
                    'error': str(e)
                })
        
        logger.info(f"Migration completed. Success: {results['successful_migrations']}, Failed: {results['failed_migrations']}")
        return results
    
    def save_migration_report(self, results: Dict[str, Any], filename: str = None):
        """Save migration results to a JSON file"""
        if not filename:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f'migration_report_{timestamp}.json'
        
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(results, f, indent=2, ensure_ascii=False)
            
            logger.info(f"Migration report saved to: {filename}")
            
        except Exception as e:
            logger.error(f"Failed to save migration report: {e}")


def main():
    """Main function to run the migration"""
    try:
        # Initialize migration tool
        migrator = ContentfulToWordPress()
        
        # Run migration
        # You can specify a content type to migrate only specific content types
        # results = migrator.migrate_content(content_type='blogPost')
        results = migrator.migrate_content()
        
        # Save migration report
        migrator.save_migration_report(results)
        
        # Print summary
        print("\n" + "="*50)
        print("MIGRATION SUMMARY")
        print("="*50)
        print(f"Total entries processed: {results['total_entries']}")
        print(f"Successful migrations: {results['successful_migrations']}")
        print(f"Failed migrations: {results['failed_migrations']}")
        
        if results['errors']:
            print(f"\nErrors encountered: {len(results['errors'])}")
            for error in results['errors'][:5]:  # Show first 5 errors
                print(f"  - {error['contentful_id']}: {error['error']}")
        
        print("\nMigration completed!")
        
    except Exception as e:
        logger.error(f"Migration failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
