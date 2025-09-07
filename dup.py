import datetime
import hashlib
import ntpath
import os
import sys
# TODO: Need to add an option to search other directories for possible duplicates.

import sqlite3

# Connect to SQLite DB (creates file if it doesn't exist)
conn = sqlite3.connect('duplicates.db')
cursor = conn.cursor()

# Create a table for duplicates
cursor.execute('''
    CREATE TABLE IF NOT EXISTS duplicates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        hash TEXT,
        path TEXT,
        fileName TEXT, 
        fileSize INTEGER
    )
''')
conn.commit()
# Create a new table for directory fingerprints
cursor.execute('DROP TABLE IF EXISTS duplicate_dirs')

cursor.execute('''
    CREATE TABLE duplicate_dirs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        hash TEXT,
        path TEXT,
        depth INTEGER,
        num_files INTEGER,
        num_subdirs INTEGER
    )
''')
conn.commit()


def save_duplicates_to_db(duplicates):
	"""
    duplicates: dict where key is file hash and value is list of file paths
    """
	for file_hash, paths in duplicates.items():
		if len(paths) < 2:
			continue  # skip non-duplicates
		for path in paths:
			try:
				filename = os.path.basename(path)
				fileSize = os.path.getsize(path)
				cursor.execute(
					"INSERT INTO duplicates (hash, path, filename, size) VALUES (?, ?, ?, ?)",
					(file_hash, path, filename, fileSize)
				)
			except Exception as e:
				print(f"Error saving {path} to DB: {e}")
	conn.commit()


def hash_directory(path, max_depth=13, current_depth=0):
	"""
    Recursively compute a hash that represents the structure and contents of a directory.

    Args:
        path (str): Path to the directory to hash.
        max_depth (int, optional): Maximum recursion depth allowed. Default is 13.
        current_depth (int, optional): Current recursion depth (used internally).

    Returns:
        tuple:
            (str, int, int) where:
                - str: A SHA-256 hash string of the directory structure and file contents,
                       or an error marker ("DEPTH_LIMIT" or "PERMISSION_DENIED").
                - int: Number of files in this directory.
                - int: Number of subdirectories in this directory.

    Notes:
        - Files are hashed individually using `hash_file(full_path)` (must be defined elsewhere).
        - Directory entries are sorted to ensure deterministic hashes.
        - If a file cannot be read, "ERROR" is stored instead of its hash.
        - If access is denied to a directory, "PERMISSION_DENIED" is returned.
    """

	# Stop recursion if depth exceeds the maximum allowed
	if current_depth > max_depth:
		return ("DEPTH_LIMIT", 0, 0)

	entries = []  # Will hold tuples describing files and subdirectories
	num_files, num_subdirs = 0, 0

	try:
		# Sort entries to ensure consistent order across different systems
		for entry in sorted(os.listdir(path)):
			full_path = os.path.join(path, entry)

			if os.path.isfile(full_path):
				# Count files
				num_files += 1
				try:
					# Add ("file", filename, file_hash)
					entries.append(("file", entry, hash_file(full_path), full_path))
				except Exception:
					# If hashing fails, mark as "ERROR"
					entries.append(("file", entry, "ERROR"))

			elif os.path.isdir(full_path):
				# Count subdirectories
				num_subdirs += 1
				# Recurse into subdirectory
				sub_hash, sub_files, sub_dirs = hash_directory(
					full_path, max_depth, current_depth + 1
				)
				# Add ("dir", dirname, hash, path, files, dirs)
				entries.append(("dir", entry, sub_hash, full_path, sub_files, sub_dirs))

	except PermissionError:
		# If access to the folder is denied, return marker
		return ("PERMISSION_DENIED", 0, 0)

	# Build the directory hash from all collected entries
	hasher = hashlib.sha256()
	for e in entries:
		hasher.update(str(e).encode())

	return (hasher.hexdigest(), num_files, num_subdirs)


def CreateDB():
	# Connect to SQLite DB (creates file if it doesn't exist)
	conn = sqlite3.connect('duplicates.db')
	cursor = conn.cursor()

	# Create a table for duplicates
	cursor.execute('''
        CREATE TABLE IF NOT EXISTS duplicates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hash TEXT,
            path TEXT,
            fileName TEXT, 
            fileSize INTEGER
        )
    ''')
	conn.commit()


def hash_file(path):
	"""

    :param path:
    :param blocksize:
    :return:
    """
	blocksize = 65536
	with open(path, 'rb') as afile:
		hasher = hashlib.md5()
		buf = afile.read(blocksize)

		try:
			while len(buf) > 0:
				hasher.update(buf)
				buf = afile.read(blocksize)
				if len(buf) <= 0:
					buf = "b"


		except:
			print("ERROR " + path + " hash " + str(hasher))
	return hasher.hexdigest()


def print_duplicate_summary():
	cursor.execute('''
        SELECT hash, COUNT(*), SUM(size)
        FROM duplicates
        GROUP BY hash
        HAVING COUNT(*) > 1
    ''')
	for hash_val, count, total_size in cursor.fetchall():
		print(f"\nHash: {hash_val} | Files: {count} | Total Size: {total_size} bytes")
		cursor.execute('SELECT filename, path, size FROM duplicates WHERE hash = ?', (hash_val,))
		for filename, path, size in cursor.fetchall():
			print(f"  - {filename} ({size} bytes) → {path}")


def save_duplicate_directories(root, max_depth=13, min_files=1, min_subdirs=0):
	"""
    Scan directories and save their hashes to DB if they meet filter criteria.
    Returns a dict of duplicate hashes.
    """
	dir_hashes = {}

	for rooter, dirs, files in os.walk(root):
		print(f"Current directory (root): {rooter}")

		if dirs:
			print(f"  Subdirectories: {', '.join(dirs)}")
		else:
			print("  No subdirectories.")

		if files:
			print(f"  Files: {', '.join(files)}")
		else:
			print("  No files.")
		print("-" * 30)

	print("Finished listing the dir and files")

	for dirpath, _, _ in os.walk(root):
		fingerprint, num_files, num_subdirs = hash_directory(dirpath, max_depth)
		print("save fingerprint to DB" + fingerprint)

		# Apply filters
		# if num_files < min_files and num_subdirs < min_subdirs:
		#     continue  # skip trivial folders

		cursor.execute('''
            INSERT INTO duplicate_dirs (hash, path, depth, num_files, num_subdirs)
            VALUES (?, ?, ?, ?, ?)
        ''', (fingerprint, dirpath, dirpath.count(os.sep), num_files, num_subdirs))
		print("Done with " + fingerprint)

		dir_hashes.setdefault(fingerprint, []).append(dirpath)

	conn.commit()
	print("debug make sure we can read the row")
	cursor.execute('''SELECT * from duplicate_dirs''')

	# Return only duplicates
	duplicates = {h: paths for h, paths in dir_hashes.items() if len(paths) > 1}
	return duplicates


def get_duplicate_directories_from_db():
	"""
    Returns duplicates from the database.
    """
	duplicates = {}
	cursor.execute('''
        SELECT hash
        FROM duplicate_dirs
        GROUP BY hash
        HAVING COUNT(*) > 1
    ''')
	for (h,) in cursor.fetchall():
		cursor.execute('''
            SELECT path, depth, num_files, num_subdirs
            FROM duplicate_dirs
            WHERE hash = ?
        ''', (h,))
		duplicates[h] = cursor.fetchall()
	return duplicates


def print_duplicate_directories():
	duplicates = get_duplicate_directories_from_db()
	if not duplicates:
		print("No duplicate folder structures found.")
	else:
		for h, paths in duplicates.items():
			print(f"\nDuplicate subtree ({len(paths)} dirs) — hash {h}:")
			for path, depth, num_files, num_subdirs in paths:
				print(f" - {path} [depth={depth}, files={num_files}, subdirs={num_subdirs}]")


def findDup(parentFolder):
	"""
    looks at all files in all folders for duplicates
    :param parentFolder:
    :return: dictionary of duplicate files in the same folder
    """
	# Dups in format {hash:[names]}
	dups = {}
	waiting = ['.', '*']
	dotcnt = 0
	# loop through the folders to find dups.
	for dirName, subdirs, fileList in os.walk(parentFolder):
		print(('\nScanning %s...' % dirName))
		for filename in fileList:
			if dotcnt > 50:
				print('\n')
				dotcnt = 0
			dotcnt = dotcnt + 1
			print((waiting[1]), end=' ')
			# Get the path to the file
			path = os.path.join(dirName, filename)
			# Calculate hash
			skip = False
			try:
				with open(path, 'rb'):
					pass
			except IOError:
				skip = True

			if not filename.startswith("~") and not skip:
				file_hash = hash_file(path)
				# Add or append the file path
				# check to see if the file is in the DB.
				if is_duplicate_in_db(path):
					save_duplicates_to_db(path)

				# TODO: Need to add the path to a new dup array with the md5 and remove the matching dup from this array.
				# then the new array can be presented to the user to choose what to delete.
				if file_hash in dups:
					dups[file_hash].append(path)
				else:
					dups[file_hash] = [path]
	return dups


def is_duplicate_in_db(path):
	"""
    Checks if the file at `path` has the same content hash as any file already in the database.
    Returns True if a match exists (duplicate), else False.
    """
	try:
		file_hash = hash_file(path)
		cursor.execute('SELECT COUNT(*) FROM duplicates WHERE hash = ?', (file_hash,))
		count = cursor.fetchone()[0]
		return count > 0
	except Exception as e:
		print(f"Error checking for duplicate: {e}")
		return False


def joinDicts(dict1, dict2):
	"""
    Joins two dictionaries
    :param dict1:
    :param dict2:
    :return:
    """
	for key in list(dict2.keys()):
		if key in dict1:
			dict1[key] = dict1[key] + dict2[key]
		else:
			dict1[key] = dict2[key]


def delete_duplicates(results):
	"""
    :param results: list of results.
    :return:
    """
	files_to_delete = []
	files_to_not_delete = []
	for res in results:
		for file in res:
			theval = path_leaf(file)
			# print theval
			# print os.path.basename(file)
			# TODO: Make the lookup a regex rather than multiple conditions
			if theval.find("(1)") != -1:
				print("found {f}".format(f=file))
				files_to_delete.append(file)
			elif theval.find("(2)") != -1:
				print("found {f}".format(f=file))
				files_to_delete.append(file)
			elif theval.find("(3)") != -1:
				print("found {f}".format(f=file))
				files_to_delete.append(file)
			else:
				files_to_not_delete.append(file)

	# TODO Need to check the list of files to see if it is a duplicate.
	print("Report: \n")
	print("number of files to delete = {numd}\n" \
	      "number of duplicated files = {numt}\n" \
	      "number of files to keep = {numk}".format(
		numd=len(files_to_delete), numt=len(results), numk=len(files_to_not_delete)))
	print("*" * 100)
	for file in files_to_not_delete:
		print("Do not delete {f}".format(f=file))
	print("*" * 100)
	delete_files(files_to_delete)


def delete_files(files):
	print("This is the files to delete")
	if len(files) > 0:
		for file in files:
			print(file)
		result = input("Do you want to delete these files? y/n \nIf you choose y the files will be deleted. n to exit.")
		# print result
		if result == "y":
			for file in files:
				# os.remove(file)
				print("{f} Deleted! ".format(f=file))
	else:
		print("There are no files to delete!")


def path_leaf(path):
	head, tail = ntpath.split(path)
	return tail or ntpath.basename(head)


def get_option(delFiles, tempresult):
	answer = input("Select the corresponding number of the file you want to delete? otherwise enter n")
	print(("You chose: " + answer + "\n"))
	if answer == "n":
		print("OK! ")
	elif answer.isdigit():
		# todo: need to get the corresponding file that matches the counter from answer.
		try:
			delFiles.append(tempresult[int(answer) - 1])
			print(("The file to delete is: %s" % delFiles[0]))
			delete_files(delFiles)
		except IndexError as e:
			print(("%s is not an option!" % answer))
			get_option(delFiles, tempresult)


def select_delete_result(f, result):
	"""
    Displays all the items in the list and asks user to select items to delete.
    :param f: The log file
    :param result: The list of files that were found to be duplicates.
    :return:
    """
	delFiles = []
	tempresult = []
	counter = 0
	for subresult in result:
		created = os.path.getctime(subresult)

		counter = counter + 1
		print(('\t(%s)\t%s \t- File Size: %sMb - Date created: %s\n' % (counter, subresult,
		                                                                str(os.path.getsize(subresult)),
		                                                                datetime.datetime.fromtimestamp(
			                                                                created).strftime('%Y-%m-%d %H:%M:%S'))))

		f.write('\t(%s)\t%s \t- File Size: %sMb - Date created: %s\n' % (counter, subresult,
		                                                                 str(os.path.getsize(subresult)),
		                                                                 datetime.datetime.fromtimestamp(
			                                                                 created).strftime('%Y-%m-%d %H:%M:%S')))
		# TODO: Get the file size and created date

		tempresult.append(subresult)
	print('___________________')
	f.write("___________________\n")
	answer = input("Select the corresponding number of the file you want to delete? otherwise enter n")
	print(("You chose: " + answer + "\n"))
	if answer == "n":
		print("OK! ")
	elif answer.isdigit():
		# todo: need to get the corresponding file that matches the counter from answer.
		try:
			delFiles.append(tempresult[int(answer) - 1])
			print(("The file to delete is: %s" % delFiles[0]))
			delete_files(delFiles)
		except IndexError as e:
			print(("%s is not an option!" % answer))
			get_option(delFiles, tempresult)



	else:
		print("OK! ")


def printResults(dict1):
	results = list([x for x in list(dict1.values()) if len(x) > 1])
	with open("duplog.txt", "a") as f:
		if len(results) > 0:

			print('Duplicates Found:')
			f.write("Duplicates Found:\n")
			print('The following files are identical. The name could differ, but the content is identical')
			f.write("The following files are identical. The name could differ, but the content is identical\n")
			print('___________________')
			f.write("___________________\n")

			# for result in results:
			# 	# select_delete_result(f, result)

			answer = input("\nDo you want to delete all the files that have (1) in them?")
			print(answer)
			if answer == "y":
				# delete_duplicates(results)
				print("\nNo files to be deleted. deleting disabled")
			elif answer == 'n':
				print("\nNo files to be deleted.")
			else:
				print("OK! ")
		else:
			print('\nNo duplicate files found.')
	f.closed


if __name__ == '__main__':
	# root_dir = "D:\Documents\iCloud\iCloudDrive\AquaProjects"
	root_dir = sys.argv[1]
	print(root_dir)
	duplicates = save_duplicate_directories(root_dir, min_files=1, min_subdirs=1)
	print(duplicates)
	print_duplicate_directories()

	# root_dir = "D:\\Documents\\Python"

	# If any argument is passed, run the duplicate deleter
	if len(sys.argv) > 1 and sys.argv[1] == "delete":
		print("Running duplicate deleter...")

		duplicates = get_duplicate_directories_from_db()
		for h, paths in duplicates.items():
			print(f"\nDuplicate group ({len(paths)} dirs):")
			for path, depth, num_files, num_subdirs in paths:
				print(f" - {path} [depth={depth}, files={num_files}, subdirs={num_subdirs}]")
				# Example: uncomment below to actually delete
				# shutil.rmtree(path)
	else:
		print("Running duplicate scanner...")
		duplicates = save_duplicate_directories(root_dir, min_files=2, min_subdirs=1)
		print_duplicate_directories()

	# try:
	#     folders = [str(sys.argv[1])]
	# except IndexError:
	#     print("Missing Directory to search!")
	#     raise ValueError("Missing Directory to search please try again.")
	# dups = {}
	# # CreateDB();
	# for i in folders:
	#     # Iterate the folders given
	#     if os.path.exists(i):
	#         # Find the duplicated files and append them to the dups
	#         joinDicts(dups, findDup(i))
	#     else:
	#         print(('%s is not a valid path, please verify' % i))
	#         sys.exit()
	# print_duplicate_summary()
