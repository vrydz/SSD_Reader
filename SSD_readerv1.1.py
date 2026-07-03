import platform
import subprocess
import json
import os
import sys
import ctypes
from datetime import datetime

class SSDReader:
    def __init__(self):
        self.os_type = platform.system().lower()
        self.ssd_list = []
        self.is_admin = self._check_admin_rights()
        
    def _check_admin_rights(self):
        """Cek apakah program berjalan dengan admin/root rights"""
        try:
            if self.os_type == "windows":
                # Cek admin Windows menggunakan ctypes
                return ctypes.windll.shell32.IsUserAnAdmin()
            else:
                # Cek root di Linux/Mac
                return os.getuid() == 0
        except:
            return False
    
    def _run_command(self, command, shell=False, use_privilege=False):
        """Helper untuk menjalankan command dengan handling privilege"""
        try:
            # Jika butuh admin tapi tidak ada, skip (kecuali command tertentu yang bisa jalan tanpa admin)
            if use_privilege and not self.is_admin:
                return ""
                
            result = subprocess.run(command, shell=shell, capture_output=True, text=True, encoding='utf-8', errors='ignore')
            return result.stdout.strip() if result.returncode == 0 else ""
        except Exception as e:
            return ""
    
    def get_ssd_info(self):
        """Fungsi utama untuk mengumpulkan semua info SSD"""
        print("=" * 70)
        print("SSD SPECIFICATION READER")
        print(f"Operating System: {platform.system()} {platform.release()}")
        print(f"Python Version: {platform.python_version()}")
        
        # Status admin
        if self.is_admin:
            print("Privilege: Administrator/Root ✅ (SMART data tersedia)")
        else:
            print("Privilege: Standard User ⚠️  (Info dasar saja, SMART memerlukan Admin/Root)")
        print("=" * 70)
        
        if self.os_type == "windows":
            self._get_windows_ssd()
        elif self.os_type == "linux":
            self._get_linux_ssd()
        elif self.os_type == "darwin":
            self._get_macos_ssd()
            
        return self.ssd_list
    
    def _get_windows_ssd(self):
        """Mendapatkan info SSD di Windows - dengan dan tanpa admin"""
        
        # Method 1: PowerShell Get-PhysicalDisk (bisa tanpa admin untuk info dasar)
        try:
            ps_cmd = 'Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, Size, SerialNumber, FirmwareVersion, BusType, HealthStatus | ConvertTo-Json'
            result = self._run_command(["powershell", "-Command", ps_cmd])
            
            if result and (result.startswith("[") or result.startswith("{")):
                try:
                    disks = json.loads(result)
                    if not isinstance(disks, list):
                        disks = [disks]
                        
                    for disk in disks:
                        if disk.get("MediaType") == "SSD":
                            ssd_info = {
                                "Device ID": disk.get("DeviceId", "N/A"),
                                "Model": disk.get("FriendlyName", "N/A"),
                                "Serial Number": disk.get("SerialNumber", "N/A") or "N/A",
                                "Firmware": disk.get("FirmwareVersion", "N/A") or "N/A",
                                "Interface": disk.get("BusType", "N/A"),
                                "Capacity": self._bytes_to_gb(disk.get("Size", 0)),
                                "Health Status": disk.get("HealthStatus", "Unknown"),
                                "Type": "SSD"
                            }
                            
                            # Coba ambil SMART hanya jika admin
                            if self.is_admin:
                                smart_data = self._get_smart_windows(disk.get("DeviceId"))
                                ssd_info.update(smart_data)
                            
                            self.ssd_list.append(ssd_info)
                except json.JSONDecodeError:
                    pass
        except Exception as e:
            pass
        
        # Method 2: WMIC (fallback, biasanya bisa tanpa admin)
        if not self.ssd_list:
            self._get_windows_wmic()
        
        # Method 3: Diskpart (info partition)
        self._get_windows_diskpart()
    
    def _get_windows_wmic(self):
        """Fallback menggunakan WMIC - info dasar"""
        try:
            # Info dasar disk
            cmd = 'wmic diskdrive where "MediaType=\'SSD\'" get Model,Size,SerialNumber,InterfaceType,FirmwareRevision /value'
            result = self._run_command(cmd, shell=True)
            
            if result:
                current = {}
                for line in result.split('\n'):
                    if '=' in line:
                        key, val = line.split('=', 1)
                        key = key.strip()
                        val = val.strip()
                        
                        if 'Model' in key:
                            if current:
                                self.ssd_list.append(current)
                            current = {"Type": "SSD (WMIC)", "Model": val}
                        elif 'Size' in key:
                            current["Capacity"] = self._bytes_to_gb(int(val))
                        elif 'SerialNumber' in key:
                            current["Serial Number"] = val if val else "N/A"
                        elif 'FirmwareRevision' in key:
                            current["Firmware"] = val if val else "N/A"
                        elif 'InterfaceType' in key:
                            current["Interface"] = val if val else "N/A"
                
                if current:
                    self.ssd_list.append(current)
                    
        except Exception as e:
            pass
    
    def _get_windows_diskpart(self):
        """Info tambahan dari diskpart (readonly)"""
        try:
            # Buat script diskpart sementara
            script = "list disk\nexit"
            with open("temp_diskpart.txt", "w") as f:
                f.write(script)
            
            result = self._run_command("diskpart /s temp_diskpart.txt", shell=True)
            
            # Cleanup
            try:
                os.remove("temp_diskpart.txt")
            except:
                pass
                
            # Parse disk size dari diskpart (opsional, untuk verifikasi)
        except:
            pass
    
    def _get_smart_windows(self, device_id):
        """Mencoba membaca SMART data di Windows - Hanya jika Admin"""
        smart_info = {}
        if not self.is_admin:
            return {"Note": "Jalankan sebagai Administrator untuk SMART data"}
            
        try:
            # Get-StorageReliabilityCounter memerlukan admin
            ps_smart = f'Get-PhysicalDisk | Where-Object DeviceId -eq {device_id} | Get-StorageReliabilityCounter | Select-Object Temperature, Wear, PowerOnHours, ReadErrorsTotal, ReadErrorsUncorrected | ConvertTo-Json'
            result = self._run_command(["powershell", "-Command", ps_smart])
            
            if result and result.startswith("{"):
                smart_data = json.loads(result)
                if isinstance(smart_data, dict):
                    if smart_data.get('Temperature'):
                        smart_info["Temperature"] = f"{smart_data['Temperature']} °C"
                    if smart_data.get('Wear') is not None:
                        smart_info["Wear Level"] = f"{smart_data['Wear']}%"
                    if smart_data.get('PowerOnHours'):
                        smart_info["Power On Hours"] = smart_data['PowerOnHours']
                    if smart_data.get('ReadErrorsTotal'):
                        smart_info["Read Errors"] = smart_data['ReadErrorsTotal']
                        
        except Exception as e:
            smart_info["SMART Error"] = "Tidak dapat membaca SMART data"
            
        return smart_info
    
    def _get_linux_ssd(self):
        """Linux - dengan fallback tanpa root"""
        
        # Method 1: NVMe (biasanya butuh root untuk smart-log, tapi list bisa tanpa)
        self._get_nvme_info()
        
        # Method 2: smartctl (butuh root untuk -a, tapi -i bisa tanpa root untuk beberapa disk)
        self._get_sata_ssd_linux()
        
        # Method 3: lsblk (tanpa root)
        self._get_linux_lsblk()
        
        # Method 4: /sys/class/block (tanpa root)
        if not self.ssd_list:
            self._get_linux_block_info()
    
    def _get_nvme_info(self):
        """NVMe SSD - coba tanpa root dulu"""
        try:
            result = self._run_command(["nvme", "list"])
            if result:
                lines = result.split('\n')[2:]  # Skip header
                for line in lines:
                    if line.strip() and '/dev/nvme' in line:
                        parts = line.split()
                        if len(parts) >= 4:
                            device = parts[0]
                            model = " ".join(parts[2:-3]) if len(parts) > 6 else "Unknown NVMe"
                            size = parts[-3] if len(parts) > 3 else "Unknown"
                            
                            ssd_info = {
                                "Device": device,
                                "Model": model,
                                "Size": size,
                                "Interface": "NVMe",
                                "Type": "SSD (NVMe)"
                            }
                            
                            # Coba SMART jika root
                            if self.is_admin:
                                detail = self._run_command(["nvme", "smart-log", device])
                                for d_line in detail.split('\n'):
                                    if "temperature" in d_line.lower():
                                        ssd_info["Temperature"] = d_line.split(':')[1].strip()
                                    elif "percentage used" in d_line.lower():
                                        try:
                                            used = int(float(d_line.split(':')[1].strip().replace('%', '')))
                                            ssd_info["Health Remaining"] = f"{100 - used}%"
                                        except:
                                            ssd_info["Percentage Used"] = d_line.split(':')[1].strip()
                                    elif "power on hours" in d_line.lower():
                                        ssd_info["Power On Hours"] = d_line.split(':')[1].strip()
                            
                            self.ssd_list.append(ssd_info)
        except FileNotFoundError:
            pass
    
    def _get_sata_ssd_linux(self):
        """SATA SSD via smartctl"""
        try:
            # Scan dulu
            disks = self._run_command(["smartctl", "--scan-open"])
            if not disks:
                return
            
            for line in disks.split('\n'):
                if '/dev/' in line and '#' not in line:
                    device = line.split()[0]
                    
                    # Coba ambil info dasar (smartctl -i) - kadang bisa tanpa root
                    info = self._run_command(["smartctl", "-i", device])
                    
                    # Cek apakah SSD
                    is_ssd = any(x in info for x in ["Solid State", "SSD", "sandforce", "nvme"])
                    
                    if is_ssd or self._is_rotational_linux(device) == False:
                        ssd_data = {"Device": device, "Type": "SSD (SATA)" if "nvme" not in device else "SSD (NVMe)"}
                        
                        # Parse info
                        for info_line in info.split('\n'):
                            if "Device Model" in info_line:
                                ssd_data["Model"] = info_line.split(':')[1].strip()
                            elif "Serial Number" in info_line:
                                ssd_data["Serial Number"] = info_line.split(':')[1].strip()
                            elif "Firmware Version" in info_line:
                                ssd_data["Firmware"] = info_line.split(':')[1].strip()
                            elif "User Capacity" in info_line:
                                cap = info_line.split('[')[1].split(']')[0] if '[' in info_line else info_line.split(':')[1].strip()
                                ssd_data["Capacity"] = cap
                            elif "SATA Version" in info_line:
                                ssd_data["SATA Version"] = info_line.split(':')[1].strip()
                        
                        # Coba SMART data lengkap jika root
                        if self.is_admin:
                            smart = self._run_command(["smartctl", "-a", device])
                            for smart_line in smart.split('\n'):
                                if "Temperature_Celsius" in smart_line:
                                    parts = smart_line.split()
                                    if len(parts) >= 10:
                                        ssd_data["Temperature"] = f"{parts[9]} °C"
                                elif "Wear_Leveling_Count" in smart_line:
                                    parts = smart_line.split()
                                    if len(parts) >= 10:
                                        ssd_data["Wear Level"] = parts[9]
                                elif "Power_On_Hours" in smart_line:
                                    parts = smart_line.split()
                                    if len(parts) >= 10:
                                        ssd_data["Power On Hours"] = parts[9]
                                elif "Percent_Lifetime_Used" in smart_line:
                                    parts = smart_line.split()
                                    if len(parts) >= 10:
                                        ssd_data["Health Used"] = f"{parts[9]}%"
                        
                        self.ssd_list.append(ssd_data)
                        
        except FileNotFoundError:
            pass
        except Exception as e:
            pass
    
    def _get_linux_lsblk(self):
        """Info dari lsblk (tanpa root)"""
        try:
            result = self._run_command(["lsblk", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TYPE", "-J"])
            if result:
                data = json.loads(result)
                for device in data.get('blockdevices', []):
                    if device.get('rota') == False:  # Non-rotational = SSD
                        # Cek belum ada di list
                        if not any(d.get("Device") == f"/dev/{device['name']}" for d in self.ssd_list):
                            self.ssd_list.append({
                                "Device": f"/dev/{device['name']}",
                                "Model": device.get('model', 'Unknown'),
                                "Size": device.get('size', 'Unknown'),
                                "Type": "SSD (Non-rotational)",
                                "Note": "Info dasar (lsblk)"
                            })
        except:
            pass
    
    def _is_rotational_linux(self, device):
        """Cek apakah rotational disk"""
        try:
            rot_path = f"/sys/block/{os.path.basename(device)}/queue/rotational"
            if os.path.exists(rot_path):
                with open(rot_path, 'r') as f:
                    return f.read().strip() == "1"
        except:
            return None
        return None
    
    def _get_linux_block_info(self):
        """Fallback terakhir menggunakan /sys"""
        try:
            block_path = "/sys/class/block"
            if not os.path.exists(block_path):
                return
                
            for device in os.listdir(block_path):
                # Skip loop devices dan cdrom
                if device.startswith("loop") or device.startswith("sr"):
                    continue
                    
                rotational = os.path.join(block_path, device, "queue/rotational")
                if os.path.exists(rotational):
                    try:
                        with open(rotational, 'r') as f:
                            is_hdd = f.read().strip()
                            if is_hdd == "0":  # SSD
                                size_file = os.path.join(block_path, device, "size")
                                size_bytes = 0
                                if os.path.exists(size_file):
                                    with open(size_file, 'r') as sf:
                                        size_bytes = int(sf.read().strip()) * 512
                                
                                # Cek model
                                model_file = os.path.join(block_path, device, "device/model")
                                model = "Unknown"
                                if os.path.exists(model_file):
                                    with open(model_file, 'r') as mf:
                                        model = mf.read().strip()
                                
                                self.ssd_list.append({
                                    "Device": f"/dev/{device}",
                                    "Model": model,
                                    "Size": self._bytes_to_gb(size_bytes),
                                    "Type": "SSD (Detected via /sys)",
                                    "Note": "Smartctl tidak terinstall atau tidak terdeteksi"
                                })
                    except:
                        continue
        except Exception as e:
            pass
    
    def _get_macos_ssd(self):
        """macOS dengan system_profiler"""
        try:
            # Coba dengan SPStorageDataType (lebih lengkap)
            result = self._run_command(["system_profiler", "SPStorageDataType"])
            
            current_ssd = {}
            in_ssd_section = False
            
            for line in result.split('\n'):
                line = line.strip()
                
                if "SSD" in line or "Solid State" in line:
                    in_ssd_section = True
                    if current_ssd:
                        self.ssd_list.append(current_ssd)
                    current_ssd = {"Type": "SSD", "Interface": "Unknown"}
                elif in_ssd_section and ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip()
                    val = val.strip()
                    
                    if "Device" in key or "Model" in key:
                        current_ssd["Model"] = val
                    elif "Serial" in key:
                        current_ssd["Serial Number"] = val
                    elif "Capacity" in key or "Size" in key:
                        current_ssd["Capacity"] = val
                    elif "Revision" in key:
                        current_ssd["Firmware"] = val
                    elif "Type" in key and "SSD" in val:
                        current_ssd["Interface"] = val
            
            if current_ssd:
                self.ssd_list.append(current_ssd)
                
        except Exception as e:
            pass
    
    def _bytes_to_gb(self, bytes_val):
        """Konversi bytes ke GB/TB"""
        try:
            bytes_val = int(bytes_val)
            gb = bytes_val / (1024**3)
            if gb > 1000:
                return f"{gb/1024:.2f} TB ({bytes_val} bytes)"
            return f"{gb:.2f} GB"
        except:
            return str(bytes_val)
    
    def display_info(self):
        """Menampilkan informasi dengan format yang rapi"""
        if not self.ssd_list:
            print("\n⚠️  Tidak ditemukan SSD atau tidak bisa mengakses storage info.")
            print("\nCoba:")
            if self.os_type == "windows":
                print("1. Jalankan: python ssd_reader.py (dari Command Prompt sebagai Administrator)")
                print("2. Klik kanan Command Prompt → Run as Administrator")
                print("3. Atau cek dengan: wmic diskdrive get model,size")
            elif self.os_type == "linux":
                print("1. Jalankan: sudo python3 ssd_reader.py")
                print("2. Atau cek dengan: lsblk")
            else:
                print("1. Jalankan: sudo python3 ssd_reader.py")
            return
        
        print(f"\nDitemukan {len(self.ssd_list)} SSD:\n")
        
        for idx, ssd in enumerate(self.ssd_list, 1):
            print(f"{'─' * 70}")
            print(f"SSD #{idx}")
            print(f"{'─' * 70}")
            
            # Urutkan kunci untuk tampilan yang rapi
            priority = ["Model", "Device", "Type", "Interface", "Capacity", "Size", 
                       "Health Status", "Health Remaining", "Serial Number", 
                       "Firmware", "Temperature", "Power On Hours", "Wear Level"]
            
            displayed = []
            for key in priority:
                if key in ssd and ssd[key]:
                    print(f"  {key:.<25} {ssd[key]}")
                    displayed.append(key)
            
            # Tampilkan sisanya
            for key, value in ssd.items():
                if key not in displayed and value and key not in ["Note"]:
                    print(f"  {key:.<25} {value}")
            
            if "Note" in ssd:
                print(f"\n  ℹ️  {ssd['Note']}")
        
        # Peringatan SMART
        if not self.is_admin:
            print(f"\n{'=' * 70}")
            print("⚠️  INFO: Untuk melihat SMART data (Temperature, Health, Power On Hours):")
            if self.os_type == "windows":
                print("    Jalankan sebagai Administrator: Right Click → Run as Administrator")
            else:
                print("    Jalankan dengan: sudo python3 ssd_reader.py")
            print("=" * 70)

def check_tools():
    """Cek tools yang tersedia"""
    tools = []
    os_type = platform.system().lower()
    
    if os_type == "linux":
        cmds = ["smartctl", "nvme", "lsblk", "hdparm"]
        for cmd in cmds:
            if subprocess.run(["which", cmd], capture_output=True).returncode == 0:
                tools.append(cmd)
    
    if tools:
        print(f"Tools tersedia: {', '.join(tools)}")
    else:
        print("Note: Install smartmontools untuk SMART data di Linux")

if __name__ == "__main__":
    # Cek tools di Linux
    if platform.system().lower() == "linux":
        check_tools()
        print("-" * 70)
    
    reader = SSDReader()
    reader.get_ssd_info()
    reader.display_info()
    
    # Tunggu input di Windows agar window tidak langsung tutup
    if platform.system().lower() == "windows":
        input("\nTekan Enter untuk keluar...")
