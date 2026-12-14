"""India search vocabulary and illustrative skill sets for the offline reviewer."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Role:
    title: str
    skills: tuple[str, ...]
    variants: tuple[str, ...] = ()


GROUPS = {
    "Software development": (
        Role("ServiceNow Developer", ("ServiceNow", "JavaScript", "REST APIs")),
        Role("Power Platform Developer", ("Power Apps", "Power Automate", "Dataverse")),
        Role("Snowflake Developer", ("Snowflake", "SQL", "Python")),
        Role("Software Engineer", ("Git", "Python", "SQL"), ("Software Developer", "Software Development Engineer")),
        Role("Frontend Developer", ("React", "TypeScript", "CSS"), ("Front End Developer", "Frontend Engineer")),
        Role("Backend Developer", ("Java", "SQL", "REST APIs"), ("Back End Developer", "Backend Engineer")),
        Role("Full Stack Developer", ("React", "Node.js", "SQL"), ("Fullstack Developer", "Full Stack Engineer")),
        Role("Web Developer", ("HTML", "CSS", "JavaScript"), ("Web Application Developer",)),
        Role("Java Developer", ("Java", "Spring Boot", "SQL"), ("Java Engineer",)),
        Role("Python Developer", ("Python", "Django", "PostgreSQL"), ("Python Engineer",)),
        Role("JavaScript Developer", ("JavaScript", "TypeScript", "Git"), ("JS Developer",)),
        Role("TypeScript Developer", ("TypeScript", "React", "Git"), ("TypeScript Engineer",)),
        Role("React Developer", ("React", "JavaScript", "CSS"), ("React.js Developer", "ReactJS Developer")),
        Role("Angular Developer", ("Angular", "TypeScript", "CSS"), ("Angular Engineer",)),
        Role("Vue.js Developer", ("Vue.js", "TypeScript", "CSS"), ("Vue Developer", "VueJS Developer")),
        Role("Node.js Developer", ("Node.js", "Express.js", "MongoDB"), ("NodeJS Developer", "Node JS Developer")),
        Role("MERN Stack Developer", ("MongoDB", "Express.js", "React", "Node.js"), ("MERN Developer",)),
        Role("PHP Developer", ("PHP", "Laravel", "MySQL"), ("PHP Engineer",)),
        Role(".NET Developer", (".NET", "C#", "SQL"), ("Dotnet Developer",)),
        Role("C# Developer", ("C#", ".NET", "SQL"), ("C# Engineer",)),
        Role("C++ Developer", ("C++", "Linux", "Git"), ("C++ Engineer",)),
        Role("Golang Developer", ("Golang", "REST APIs", "Docker"), ("Go Developer",)),
        Role("Rust Developer", ("Rust", "Linux", "Git"), ("Rust Engineer",)),
        Role("Ruby on Rails Developer", ("Ruby on Rails", "PostgreSQL", "Git"), ("Rails Developer",)),
        Role("Salesforce Developer", ("Apex", "Salesforce", "SOQL"), ("Salesforce Engineer",)),
        Role("SAP Developer", ("SAP", "ABAP", "SQL"), ("SAP ABAP Developer",)),
        Role("Game Developer", ("Unity", "C#", "Game Design"), ("Game Programmer",)),
        Role("Blockchain Developer", ("Solidity", "Smart Contracts", "JavaScript"), ("Blockchain Engineer",)),
        Role("Software Architect", ("System Design", "Microservices", "Cloud Architecture"), ("Software Systems Architect",)),
        Role("Engineering Manager", ("Technical Leadership", "Team Management", "System Design")),
    ),
    "Mobile development": (
        Role("Mobile App Developer", ("Mobile Development", "REST APIs", "Git"), ("Mobile Developer", "Mobile Engineer")),
        Role("Android Developer", ("Kotlin", "Android SDK", "Java"), ("Android Engineer",)),
        Role("iOS Developer", ("Swift", "SwiftUI", "Xcode"), ("iOS Engineer",)),
        Role("Flutter Developer", ("Dart", "Flutter", "REST APIs"), ("Flutter Engineer",)),
        Role("React Native Developer", ("React Native", "TypeScript", "Git"), ("React Native Engineer",)),
    ),
    "Data, AI & analytics": (
        Role("Data Analyst", ("SQL", "Python", "Tableau"), ("Data Analytics Analyst", "Analytics Analyst")),
        Role("Data Scientist", ("Python", "Statistics", "Machine Learning")),
        Role("Data Engineer", ("SQL", "Apache Spark", "Python"), ("Big Data Engineer",)),
        Role("Analytics Engineer", ("SQL", "dbt", "Data Modeling")),
        Role("Machine Learning Engineer", ("Python", "PyTorch", "Machine Learning"), ("ML Engineer",)),
        Role("AI Engineer", ("Python", "Deep Learning", "PyTorch"), ("Artificial Intelligence Engineer",)),
        Role("Generative AI Engineer", ("Python", "LangChain", "RAG"), ("GenAI Engineer", "LLM Engineer")),
        Role("NLP Engineer", ("Python", "Transformers", "NLP"), ("Natural Language Processing Engineer",)),
        Role("Computer Vision Engineer", ("OpenCV", "Python", "PyTorch"), ("Computer Vision Developer",)),
        Role("MLOps Engineer", ("MLflow", "Docker", "Kubernetes"), ("Machine Learning Operations Engineer",)),
        Role("Business Intelligence Analyst", ("Power BI", "SQL", "Data Visualization"), ("BI Analyst",)),
        Role("Power BI Developer", ("Power BI", "DAX", "SQL"), ("PowerBI Developer",)),
        Role("SQL Developer", ("SQL", "Data Modeling", "PostgreSQL"), ("SQL Programmer",)),
        Role("Database Administrator", ("SQL", "Database Administration", "Linux"), ("DBA",)),
        Role("Data Architect", ("Data Modeling", "Data Warehousing", "SQL")),
    ),
    "Cloud, infrastructure & security": (
        Role("DevOps Engineer", ("Docker", "Kubernetes", "CI/CD"), ("DevOps Specialist",)),
        Role("Site Reliability Engineer", ("Linux", "Observability", "Kubernetes"), ("SRE",)),
        Role("Platform Engineer", ("Kubernetes", "Terraform", "Linux")),
        Role("Cloud Engineer", ("Terraform", "Linux", "Cloud Architecture"), ("Cloud Infrastructure Engineer",)),
        Role("AWS Engineer", ("Amazon Web Services", "Terraform", "Linux"), ("AWS Cloud Engineer",)),
        Role("Azure Engineer", ("Microsoft Azure", "Terraform", "PowerShell"), ("Azure Cloud Engineer",)),
        Role("GCP Engineer", ("Google Cloud", "Terraform", "Kubernetes"), ("Google Cloud Engineer",)),
        Role("Cloud Architect", ("Cloud Architecture", "Networking", "Terraform")),
        Role("Network Engineer", ("Networking", "Routing", "Switching"), ("Network Infrastructure Engineer",)),
        Role("Systems Administrator", ("Linux", "PowerShell", "Networking"), ("System Administrator",)),
        Role("Cybersecurity Analyst", ("SIEM", "Incident Response", "Risk Assessment"), ("Cyber Security Analyst",)),
        Role("Security Engineer", ("Identity Management", "Cloud Security", "Incident Response")),
        Role("Technical Support Engineer", ("Troubleshooting", "Networking", "Linux"), ("IT Support Engineer",)),
    ),
    "Quality & testing": (
        Role("QA Engineer", ("Test Planning", "Regression Testing", "SQL"), ("Quality Assurance Engineer", "Test Engineer")),
        Role("Automation Test Engineer", ("Selenium", "Java", "API Testing"), ("QA Automation Engineer",)),
        Role("Software Development Engineer in Test", ("Playwright", "TypeScript", "CI/CD"), ("SDET",)),
        Role("Manual Tester", ("Test Cases", "Regression Testing", "Jira"), ("Manual Test Engineer",)),
        Role("Performance Test Engineer", ("JMeter", "Load Testing", "Observability"), ("Performance Testing Engineer",)),
    ),
    "Core engineering": (
        Role("Mechanical Engineer", ("SolidWorks", "AutoCAD", "Finite Element Analysis"), ("Mechanical Design Engineer",)),
        Role("Civil Engineer", ("AutoCAD", "Structural Analysis", "Site Planning")),
        Role("Electrical Engineer", ("Circuit Design", "Power Systems", "MATLAB")),
        Role("Electronics Engineer", ("PCB Design", "Circuit Design", "MATLAB")),
        Role("Embedded Systems Engineer", ("Embedded C", "Microcontrollers", "RTOS"), ("Embedded Engineer",)),
        Role("VLSI Engineer", ("Verilog", "Digital Design", "Timing Analysis"), ("VLSI Design Engineer",)),
        Role("Automotive Engineer", ("CAD", "MATLAB", "Vehicle Dynamics")),
        Role("Chemical Engineer", ("Process Design", "Process Safety", "Simulation")),
        Role("Manufacturing Engineer", ("Lean Manufacturing", "Six Sigma", "Process Improvement")),
        Role("Industrial Engineer", ("Process Improvement", "Six Sigma", "Operations Research")),
        Role("Robotics Engineer", ("ROS", "C++", "Control Systems"), ("Robotics Systems Engineer",)),
        Role("Structural Engineer", ("Structural Analysis", "AutoCAD", "ETABS")),
        Role("Site Engineer", ("Site Planning", "AutoCAD", "Quantity Surveying")),
        Role("Production Engineer", ("Production Planning", "Quality Control", "Lean Manufacturing")),
    ),
    "Finance, banking & accounting": (
        Role("Cost Accountant", ("Cost Accounting", "Budgeting", "Microsoft Excel")),
        Role("GST Consultant", ("GST", "Taxation", "Reconciliation"), ("Goods and Services Tax Consultant",)),
        Role("Fraud Analyst", ("Fraud Detection", "SQL", "Risk Assessment"), ("Fraud Analysis Specialist",)),
        Role("Financial Analyst", ("Financial Modeling", "Microsoft Excel", "Forecasting"), ("Finance Analyst",)),
        Role("Financial Planning and Analysis Analyst", ("Budgeting", "Forecasting", "Financial Modeling"), ("FP&A Analyst",)),
        Role("Finance Manager", ("Budgeting", "Financial Reporting", "Forecasting"), ("Financial Manager",)),
        Role("Accountant", ("Accounting", "Tally", "GST")),
        Role("Chartered Accountant", ("Auditing", "Taxation", "Financial Reporting"), ("CA",)),
        Role("Accounts Executive", ("Tally", "GST", "Reconciliation")),
        Role("Accounts Payable Specialist", ("Accounts Payable", "Reconciliation", "SAP")),
        Role("Accounts Receivable Specialist", ("Accounts Receivable", "Reconciliation", "SAP")),
        Role("Tax Analyst", ("GST", "Taxation", "Microsoft Excel"), ("Taxation Analyst",)),
        Role("Internal Auditor", ("Auditing", "Internal Controls", "Risk Assessment")),
        Role("Investment Banking Analyst", ("Valuation", "Financial Modeling", "Due Diligence")),
        Role("Equity Research Analyst", ("Equity Research", "Valuation", "Financial Modeling")),
        Role("Credit Analyst", ("Credit Analysis", "Financial Statements", "Risk Assessment")),
        Role("Risk Analyst", ("Risk Management", "Statistics", "SQL"), ("Financial Risk Analyst",)),
        Role("Treasury Analyst", ("Cash Management", "Liquidity Management", "Forecasting")),
        Role("Bank Relationship Manager", ("Retail Banking", "Relationship Management", "Sales")),
        Role("Loan Officer", ("Lending", "Credit Analysis", "Documentation"), ("Lending Officer",)),
        Role("Compliance Analyst", ("Compliance", "Risk Assessment", "Internal Controls")),
        Role("Actuarial Analyst", ("Statistics", "Insurance", "Microsoft Excel")),
    ),
    "Product & delivery": (
        Role("Growth Product Manager", ("Product Analytics", "A/B Testing", "Roadmapping")),
        Role("Digital Product Manager", ("Product Strategy", "Prioritization", "User Research")),
        Role("Product Manager", ("Product Strategy", "Roadmapping", "User Research"), ("Product Mgr",)),
        Role("Associate Product Manager", ("Product Analytics", "User Research", "Prioritization"), ("APM",)),
        Role("Technical Product Manager", ("Product Strategy", "REST APIs", "Roadmapping")),
        Role("Product Owner", ("Backlog Management", "Scrum", "User Stories")),
        Role("Product Analyst", ("SQL", "Product Analytics", "A/B Testing"), ("Product Analytics Analyst",)),
        Role("Product Marketing Manager", ("Go-to-Market Strategy", "Positioning", "Market Research")),
        Role("Product Operations Manager", ("Product Analytics", "Process Improvement", "Roadmapping"), ("Product Ops Manager",)),
        Role("Project Manager", ("Project Planning", "Risk Management", "Stakeholder Management")),
        Role("Program Manager", ("Program Management", "Budgeting", "Stakeholder Management"), ("Programme Manager",)),
        Role("Scrum Master", ("Scrum", "Agile Coaching", "Jira")),
        Role("Business Analyst", ("Requirements Analysis", "Process Mapping", "SQL")),
    ),
    "Design & research": (
        Role("Product Designer", ("Figma", "Prototyping", "User Research")),
        Role("UI/UX Designer", ("Figma", "Wireframing", "Usability Testing"), ("UI UX Designer", "UX/UI Designer")),
        Role("UX Designer", ("User Research", "Prototyping", "Interaction Design"), ("User Experience Designer",)),
        Role("UI Designer", ("Figma", "Design Systems", "Typography"), ("User Interface Designer",)),
        Role("UX Researcher", ("User Interviews", "Usability Testing", "Survey Design"), ("User Experience Researcher",)),
        Role("Graphic Designer", ("Adobe Illustrator", "Photoshop", "Typography")),
    ),
    "Sales & marketing": (
        Role("Sales Executive", ("Sales", "Negotiation", "CRM")),
        Role("Sales Manager", ("Sales", "Team Management", "Forecasting")),
        Role("Business Development Executive", ("Lead Generation", "Sales", "CRM"), ("BDE",)),
        Role("Account Manager", ("Account Management", "CRM", "Negotiation")),
        Role("Digital Marketing Specialist", ("SEO", "Google Analytics", "Paid Media")),
        Role("Marketing Manager", ("Marketing Strategy", "Market Research", "Campaign Management")),
        Role("SEO Specialist", ("SEO", "Keyword Research", "Google Analytics"), ("Search Engine Optimization Specialist",)),
        Role("Content Writer", ("Copywriting", "Editing", "SEO")),
    ),
    "People & operations": (
        Role("HR Manager", ("Employee Relations", "Performance Management", "Recruiting"), ("Human Resources Manager",)),
        Role("Recruiter", ("Sourcing", "Interviewing", "Recruiting"), ("Talent Acquisition Specialist",)),
        Role("Technical Recruiter", ("Technical Screening", "Sourcing", "Interviewing"), ("IT Recruiter",)),
        Role("HR Business Partner", ("Employee Relations", "Workforce Planning", "HR Analytics"), ("HRBP",)),
        Role("Operations Manager", ("Process Improvement", "Team Management", "Budgeting"), ("Manager of Operations",)),
        Role("Supply Chain Analyst", ("Demand Planning", "Inventory Management", "Microsoft Excel"), ("Supply Chain Analytics Analyst",)),
        Role("Procurement Specialist", ("Procurement", "Negotiation", "Supplier Management"), ("Purchasing Specialist",)),
        Role("Customer Success Manager", ("Customer Retention", "CRM", "Account Management")),
        Role("Customer Support Executive", ("Customer Support", "Troubleshooting", "CRM")),
    ),
    "Healthcare & education": (
        Role("Physiotherapist", ("Rehabilitation", "Patient Care", "Clinical Documentation"), ("Physical Therapist",)),
        Role("Clinical Research Associate", ("Clinical Trials", "Clinical Documentation", "Good Clinical Practice")),
        Role("Registered Nurse", ("Patient Care", "Clinical Documentation", "Care Coordination"), ("Registered Staff Nurse",)),
        Role("Pharmacist", ("Pharmacy", "Inventory Management", "Patient Counseling")),
        Role("Medical Coder", ("Medical Coding", "ICD-10", "Clinical Documentation"), ("Medical Coding Specialist",)),
        Role("Teacher", ("Lesson Planning", "Classroom Management", "Assessment")),
        Role("Instructional Designer", ("Curriculum Design", "E-Learning", "Storyboarding")),
    ),
}

CITIES = {
    "Faridabad": "Haryana", "Ghaziabad": "Uttar Pradesh", "Greater Noida": "Uttar Pradesh",
    "Nashik": "Maharashtra", "Rajkot": "Gujarat", "Madurai": "Tamil Nadu",
    "Bengaluru": "Karnataka", "Mumbai": "Maharashtra", "Hyderabad": "Telangana",
    "Pune": "Maharashtra", "Delhi": "Delhi", "New Delhi": "Delhi", "Gurugram": "Haryana",
    "Noida": "Uttar Pradesh", "Chennai": "Tamil Nadu", "Kolkata": "West Bengal",
    "Ahmedabad": "Gujarat", "Jaipur": "Rajasthan", "Kochi": "Kerala", "Chandigarh": "Chandigarh",
    "Indore": "Madhya Pradesh", "Coimbatore": "Tamil Nadu", "Lucknow": "Uttar Pradesh",
    "Bhubaneswar": "Odisha", "Nagpur": "Maharashtra", "Surat": "Gujarat", "Mysuru": "Karnataka",
    "Thiruvananthapuram": "Kerala", "Visakhapatnam": "Andhra Pradesh", "Vadodara": "Gujarat",
    "Navi Mumbai": "Maharashtra", "Thane": "Maharashtra", "Patna": "Bihar", "Bhopal": "Madhya Pradesh",
    "Guwahati": "Assam", "Mohali": "Punjab", "Kanpur": "Uttar Pradesh", "Mangaluru": "Karnataka",
}

# Product search boundaries, not an administrative definition of the entire region.
METROS = {"Delhi NCR": ("Delhi", "New Delhi", "Gurugram", "Noida", "Greater Noida", "Faridabad", "Ghaziabad")}
CITY_NAMES = {city.casefold(): city for city in (*CITIES, *METROS)}
CITY_NAMES.update({
    "delhi-ncr": "Delhi NCR", "delhi ncr": "Delhi NCR", "nasik": "Nashik",
    "bangalore": "Bengaluru", "bombay": "Mumbai", "gurgaon": "Gurugram", "calcutta": "Kolkata",
    "madras": "Chennai", "mysore": "Mysuru", "cochin": "Kochi", "trivandrum": "Thiruvananthapuram",
    "vizag": "Visakhapatnam", "baroda": "Vadodara", "mangalore": "Mangaluru",
})


def title_key(title: str) -> str:
    return " ".join(title.casefold().replace("-", " ").split())


ROLES = {
    title_key(name): role for group in GROUPS.values() for role in group
    for name in (role.title, *role.variants)
}
ROLES.update({
    "sde": ROLES["software engineer"], "swe": ROLES["software engineer"],
    "front end engineer": ROLES["frontend developer"], "back end engineer": ROLES["backend developer"],
    "fullstack engineer": ROLES["full stack developer"], "react js developer": ROLES["react developer"],
})


def _names(names: dict) -> re.Pattern:
    alternatives = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(r"(?<![\w+#])(?:" + alternatives + r")(?![\w+#])")


ROLE_PATTERN = _names(ROLES)
CITY_PATTERN = _names(CITY_NAMES)


def alternatives_for(title: str) -> tuple[str, ...]:
    role = ROLES.get(title_key(title))
    if not role:
        return ()
    return tuple(name for name in (role.title, *role.variants) if title_key(name) != title_key(title))[:2]
